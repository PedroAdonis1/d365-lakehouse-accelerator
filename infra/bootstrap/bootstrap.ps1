<#
.SYNOPSIS
  One-time bootstrap for the D365 Lakehouse Accelerator. Run once, by a human, after `az login`.

.DESCRIPTION
  Creates what Terraform cannot own itself (the chicken-and-egg resources):
    1. A resource group and storage account for the Terraform remote state
       (Entra ID auth only, shared keys disabled).
    2. The environment resource group that Terraform deploys into.
    3. A Microsoft Entra app + service principal for GitHub Actions with OIDC
       federated credentials (no client secret), RBAC scoped to the
       environment resource group only.

  The script is idempotent: re-running it does not duplicate anything.

.EXAMPLE
  ./infra/bootstrap/bootstrap.ps1 -StateStorageAccount sttfd365lh1234
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-z0-9]{3,24}$')]
    [string]$StateStorageAccount,

    [string]$Location = 'westeurope',
    [string]$Prefix = 'd365lh',
    [string]$Environment = 'dev',
    [string]$GitHubOwner = 'PedroAdonis1',
    [string]$GitHubRepo = 'd365-lakehouse-accelerator'
)

# Native-command failures are checked through $LASTEXITCODE (Invoke-Az); 'Continue' avoids
# Windows PowerShell 5.1 turning harmless az warnings on stderr into terminating errors.
$ErrorActionPreference = 'Continue'

function Invoke-Az {
    # Runs an az command and fails fast on a non-zero exit code.
    $output = & az @args
    if ($LASTEXITCODE -ne 0) { throw "az $($args -join ' ') failed (exit $LASTEXITCODE)" }
    return $output
}

# Note: JMESPath queries avoid parentheses (e.g. length(@)): on Windows `az` is a .cmd file and
# cmd.exe misparses unquoted arguments with parentheses ("-o was unexpected at this time").
# Results are counted in PowerShell instead.
function Get-Lines {
    return @($input | Where-Object { $_ })
}

function Set-RoleAssignment {
    param([string]$ObjectId, [string]$PrincipalType, [string]$Role, [string]$Scope)
    $existing = Invoke-Az role assignment list --assignee $ObjectId --role $Role --scope $Scope --query '[].id' -o tsv | Get-Lines
    if ($existing.Count -eq 0) {
        Invoke-Az role assignment create --assignee-object-id $ObjectId --assignee-principal-type $PrincipalType `
            --role $Role --scope $Scope -o none | Out-Null
        Write-Host "  + $Role -> $PrincipalType $ObjectId"
    } else {
        Write-Host "  = $Role already assigned"
    }
}

$subscriptionId = Invoke-Az account show --query id -o tsv
$tenantId = Invoke-Az account show --query tenantId -o tsv
$myObjectId = Invoke-Az ad signed-in-user show --query id -o tsv
$tags = @('project=d365-lakehouse-accelerator', 'managed_by=bootstrap')

Write-Host "Subscription: $subscriptionId"

# --- 1. Terraform remote state -------------------------------------------------
$stateRg = "rg-$Prefix-tfstate"
Write-Host "`n[1/3] Terraform state: $stateRg / $StateStorageAccount"
Invoke-Az group create -n $stateRg -l $Location --tags @tags -o none | Out-Null

$exists = Invoke-Az storage account list -g $stateRg --query "[? name == '$StateStorageAccount'].name" -o tsv | Get-Lines
if ($exists.Count -eq 0) {
    Invoke-Az storage account create -n $StateStorageAccount -g $stateRg -l $Location `
        --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 `
        --allow-blob-public-access false --allow-shared-key-access false --tags @tags -o none | Out-Null
}
$stateSaId = Invoke-Az storage account show -n $StateStorageAccount -g $stateRg --query id -o tsv
Set-RoleAssignment -ObjectId $myObjectId -PrincipalType User -Role 'Storage Blob Data Contributor' -Scope $stateSaId

# RBAC can take a minute to propagate; retry the data-plane call.
$created = $false
for ($i = 1; $i -le 18 -and -not $created; $i++) {
    & az storage container create -n tfstate --account-name $StateStorageAccount --auth-mode login -o none 2>$null
    if ($LASTEXITCODE -eq 0) { $created = $true } else { Write-Host '  waiting for RBAC propagation...'; Start-Sleep -Seconds 10 }
}
if (-not $created) { throw 'Could not create the tfstate container. Re-run the script in a few minutes.' }

# --- 2. Environment resource group -------------------------------------------
$envRg = "rg-$Prefix-$Environment"
Write-Host "`n[2/3] Environment resource group: $envRg"
Invoke-Az group create -n $envRg -l $Location --tags @tags "environment=$Environment" -o none | Out-Null
$envRgId = Invoke-Az group show -n $envRg --query id -o tsv

# --- 3. GitHub Actions identity (OIDC, no secret) ------------------------------
$appName = "sp-$Prefix-github-$Environment"
Write-Host "`n[3/3] GitHub Actions identity: $appName"
$appId = Invoke-Az ad app list --display-name $appName --query '[0].appId' -o tsv
if (-not $appId) { $appId = Invoke-Az ad app create --display-name $appName --query appId -o tsv }
$spObjectId = & az ad sp show --id $appId --query id -o tsv 2>$null
if ($LASTEXITCODE -ne 0 -or -not $spObjectId) { $spObjectId = Invoke-Az ad sp create --id $appId --query id -o tsv }

# Least privilege: the environment resource group only (plus state access).
Set-RoleAssignment -ObjectId $spObjectId -PrincipalType ServicePrincipal -Role 'Contributor' -Scope $envRgId
Set-RoleAssignment -ObjectId $spObjectId -PrincipalType ServicePrincipal -Role 'Role Based Access Control Administrator' -Scope $envRgId
Set-RoleAssignment -ObjectId $spObjectId -PrincipalType ServicePrincipal -Role 'Storage Blob Data Contributor' -Scope $stateSaId

# Repositories created after 2026-07-15 use the immutable OIDC subject format:
#   repo:<owner>@<owner_id>/<repo>@<repo_id>:<context>
$repoInfo = Invoke-RestMethod "https://api.github.com/repos/$GitHubOwner/$GitHubRepo"
$subjectPrefix = "repo:$GitHubOwner@$($repoInfo.owner.id)/$GitHubRepo@$($repoInfo.id)"
Write-Host "  OIDC subject prefix: $subjectPrefix"
Write-Host '  (check it matches GitHub > repo Settings > Actions > OIDC > Default subject claim prefix)'

$credentials = @(
    @{ name = "gh-env-$Environment"; subject = "${subjectPrefix}:environment:$Environment" },
    @{ name = 'gh-pull-request'; subject = "${subjectPrefix}:pull_request" }
)
$existing = @(Invoke-Az ad app federated-credential list --id $appId --query '[].name' -o tsv)
foreach ($cred in $credentials) {
    if ($existing -contains $cred.name) { Write-Host "  = federated credential $($cred.name) exists"; continue }
    $file = (New-TemporaryFile).FullName
    @{
        name      = $cred.name
        issuer    = 'https://token.actions.githubusercontent.com'
        subject   = $cred.subject
        audiences = @('api://AzureADTokenExchange')
    } | ConvertTo-Json | ForEach-Object { [IO.File]::WriteAllText($file, $_) }  # UTF-8 without BOM
    Invoke-Az ad app federated-credential create --id $appId --parameters "@$file" -o none | Out-Null
    Remove-Item $file
    Write-Host "  + federated credential $($cred.name) -> $($cred.subject)"
}

# --- Summary --------------------------------------------------------------------
Write-Host "`nDone. Values you need next:" -ForegroundColor Green
Write-Host @"

terraform.tfvars (infra/terraform, never committed):
  subscription_id             = "$subscriptionId"
  resource_group_name         = "$envRg"
  ci_principal_application_id = "$appId"

terraform init:
  -backend-config="storage_account_name=$StateStorageAccount"

GitHub > Settings > Secrets and variables > Actions > Variables:
  AZURE_CLIENT_ID       = $appId
  AZURE_TENANT_ID       = $tenantId
  AZURE_SUBSCRIPTION_ID = $subscriptionId
  TF_STATE_ACCOUNT      = $StateStorageAccount
"@
