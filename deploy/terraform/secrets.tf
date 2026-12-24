# Passwords are generated during apply and written straight to Secrets Manager. They never enter the state file.
ephemeral "random_password" "generated" {
  for_each = toset(["owner", "app", "ledger", "kafka", "sponsor", "partner"])
  length   = 40
  special  = false
}

locals {
  secret_names = {
    # MSK requires this prefix.
    kafka                 = "AmazonMSK_${local.name}"
    owner_database_url    = "${local.name}/owner-database-url"
    app_database_url      = "${local.name}/app-database-url"
    ledger_database_url   = "${local.name}/ledger-database-url"
    sponsor_client_secret = "${local.name}/sponsor-client-secret"
    partner_client_secret = "${local.name}/partner-client-secret"
  }
}

resource "aws_secretsmanager_secret" "main" {
  for_each   = local.secret_names
  name       = each.value
  kms_key_id = aws_kms_key.main.arn
}

resource "aws_secretsmanager_secret_version" "database" {
  for_each  = { owner = "aitp_owner", app = "aitp_app", ledger = "aitp_ledger" }
  secret_id = aws_secretsmanager_secret.main["${each.key}_database_url"].id
  secret_string_wo = format(
    "postgresql+psycopg://%s:%s@%s/aitp?sslmode=require",
    each.value, ephemeral.random_password.generated[each.key].result, aws_db_instance.main.endpoint,
  )
  secret_string_wo_version = var.secrets_version
}

resource "aws_secretsmanager_secret_version" "kafka" {
  secret_id = aws_secretsmanager_secret.main["kafka"].id
  secret_string_wo = jsonencode({
    username = "aitp"
    password = ephemeral.random_password.generated["kafka"].result
  })
  secret_string_wo_version = var.secrets_version
}

resource "aws_secretsmanager_secret_version" "client" {
  for_each                 = toset(["sponsor", "partner"])
  secret_id                = aws_secretsmanager_secret.main["${each.key}_client_secret"].id
  secret_string_wo         = ephemeral.random_password.generated[each.key].result
  secret_string_wo_version = var.secrets_version
}
