resource "aws_cloudwatch_log_group" "main" {
  name              = "/aitp/${var.environment}"
  retention_in_days = 90
  kms_key_id        = aws_kms_key.main.arn
  depends_on        = [aws_kms_key_policy.main]
}

resource "aws_ecs_cluster" "main" {
  name = local.name
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_service_discovery_private_dns_namespace" "main" {
  name = "${local.name}.internal"
  vpc  = aws_vpc.main.id
}

locals {
  dns = aws_service_discovery_private_dns_namespace.main.name

  settings = {
    AITP_ENVIRONMENT       = var.environment
    AITP_KAFKA_BOOTSTRAP   = aws_msk_cluster.main.bootstrap_brokers_sasl_scram
    AITP_KAFKA_REPLICATION = "2"
    AITP_REDIS_URL         = "rediss://${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0"
    AITP_OIDC_ISSUER       = "http://identity.${local.dns}:8090"
    AITP_OIDC_JWKS_URL     = "http://identity.${local.dns}:8090/jwks"
    AITP_SPONSOR_URL       = "http://sponsor.${local.dns}:8092"
    AITP_API_PUBLIC_URL    = "http://api.${local.dns}:8000"
    AITP_MCP_URL           = "http://mcp.${local.dns}:8091/mcp"
  }

  secret = { for k, s in aws_secretsmanager_secret.main : k => s.arn }
  database = {
    AITP_APP_DATABASE_URL    = local.secret["app_database_url"]
    AITP_LEDGER_DATABASE_URL = local.secret["ledger_database_url"]
  }
  kafka_login = {
    AITP_KAFKA_USERNAME = "${local.secret["kafka"]}:username::"
    AITP_KAFKA_PASSWORD = "${local.secret["kafka"]}:password::"
  }
  sponsor_secret = { AITP_SPONSOR_CLIENT_SECRET = local.secret["sponsor_client_secret"] }
  partner_secret = { AITP_PARTNER_CLIENT_SECRET = local.secret["partner_client_secret"] }
  uvicorn        = ["--host", "0.0.0.0", "--no-access-log", "--port"]

  # Each process receives only the secrets it uses. Identity and sponsor are simulators for the demonstration.
  services = {
    web = {
      image = var.web_image, port = 3000, cpu = 512, memory = 1024, count = 2, health = "/signin", command = null
      settings = {
        AITP_API_URL      = "http://api.${local.dns}:8000"
        AITP_IDENTITY_URL = "http://identity.${local.dns}:8090"
        COOKIE_SECURE     = "true"
      }
      secrets = {}
    }
    api = {
      image    = var.backend_image, port = 8000, cpu = 512, memory = 1024, count = 2, health = "/ready"
      command  = concat(["uvicorn", "aitp.api.main:app"], local.uvicorn, ["8000"])
      settings = local.settings
      secrets  = merge(local.database, local.sponsor_secret)
    }
    worker = {
      image    = var.backend_image, port = 9100, cpu = 512, memory = 1024, count = 1, health = "/metrics"
      command  = ["python", "-m", "aitp.worker"]
      settings = local.settings
      secrets  = merge(local.database, local.kafka_login, local.sponsor_secret)
    }
    mcp = {
      image    = var.backend_image, port = 8091, cpu = 256, memory = 512, count = 1, health = "/health"
      command  = ["python", "-m", "aitp.mcp_server"]
      settings = local.settings
      secrets  = local.database
    }
    identity = {
      image    = var.backend_image, port = 8090, cpu = 256, memory = 512, count = 1, health = "/health"
      command  = concat(["uvicorn", "aitp.demo_idp:app"], local.uvicorn, ["8090"])
      settings = local.settings
      secrets  = local.partner_secret
    }
    sponsor = {
      image   = var.backend_image, port = 8092, cpu = 256, memory = 512, count = 1, health = "/health"
      command = concat(["uvicorn", "aitp.sponsor_sim:app"], local.uvicorn, ["8092"])
      settings = merge(local.settings, {
        SPONSOR_PLATFORM_URL = "http://api.${local.dns}:8000"
        SPONSOR_IDENTITY_URL = "http://identity.${local.dns}:8090"
      })
      secrets = merge(local.sponsor_secret, local.partner_secret)
    }
  }
  # Not services: the one-off task that owns the schema.
  tasks = merge(local.services, {
    setup = {
      image    = var.backend_image, port = null, cpu = 512, memory = 1024, count = 0, health = null
      command  = ["sh", "-c", "python -m aitp.migrate && python -m aitp.seed"]
      settings = local.settings
      secrets  = merge(local.database, { AITP_OWNER_DATABASE_URL = local.secret["owner_database_url"] })
    }
  })
}

data "aws_iam_policy_document" "ecs" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# One start-up role per process, able to read only that process's secrets.
resource "aws_iam_role" "start" {
  for_each           = local.tasks
  name               = "${local.name}-${each.key}-start"
  assume_role_policy = data.aws_iam_policy_document.ecs.json
}

resource "aws_iam_role_policy_attachment" "start" {
  for_each   = local.tasks
  role       = aws_iam_role.start[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "secrets" {
  for_each = { for name, t in local.tasks : name => t if name != "web" }
  name     = "secrets"
  role     = aws_iam_role.start[each.key].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = "secretsmanager:GetSecretValue"
        # Drop the ":username::" selector that ECS uses.
        Resource = distinct([for arn in values(each.value.secrets) : join(":", slice(split(":", arn), 0, 7))])
      },
      { Effect = "Allow", Action = "kms:Decrypt", Resource = aws_kms_key.main.arn },
    ]
  })
}

# What the running code may do in AWS: nothing.
resource "aws_iam_role" "run" {
  name               = "${local.name}-run"
  assume_role_policy = data.aws_iam_policy_document.ecs.json
}

resource "aws_ecs_task_definition" "main" {
  for_each                 = local.tasks
  family                   = "${local.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.start[each.key].arn
  task_role_arn            = aws_iam_role.run.arn
  container_definitions = jsonencode([merge(
    {
      name            = each.key
      image           = each.value.image
      essential       = true
      environment     = [for k, v in each.value.settings : { name = k, value = v }]
      secrets         = [for k, v in each.value.secrets : { name = k, valueFrom = v }]
      portMappings    = each.value.port == null ? [] : [{ containerPort = each.value.port }]
      linuxParameters = { initProcessEnabled = true, capabilities = { drop = ["ALL"] } }
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.main.name
          "awslogs-region"        = var.region
          "awslogs-stream-prefix" = each.key
        }
      }
    },
    each.value.command == null ? {} : { command = each.value.command },
    each.value.health == null ? {} : {
      healthCheck = {
        interval    = 15
        retries     = 3
        startPeriod = 60
        command = each.key == "web" ? [
          "CMD", "node", "-e", "fetch('http://127.0.0.1:3000/signin').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
          ] : [
          "CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${each.value.port}${each.value.health}')"
        ]
      }
    },
  )])
}

resource "aws_service_discovery_service" "main" {
  for_each = local.services
  name     = each.key
  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.main.id
    dns_records {
      ttl  = 10
      type = "A"
    }
  }
}

resource "aws_ecs_service" "main" {
  for_each        = local.services
  name            = each.key
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.main[each.key].arn
  desired_count   = each.value.count
  launch_type     = "FARGATE"
  network_configuration {
    subnets         = aws_subnet.app[*].id
    security_groups = [aws_security_group.app.id]
  }
  service_registries {
    registry_arn = aws_service_discovery_service.main[each.key].arn
  }
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  dynamic "load_balancer" {
    for_each = each.key == "web" ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.web.arn
      container_name   = "web"
      container_port   = 3000
    }
  }
  depends_on = [aws_lb_listener.https, aws_iam_role_policy.secrets, aws_msk_scram_secret_association.main]
}

# Only the web application faces the load balancer. The API stays private.
resource "aws_lb" "main" {
  name                       = local.name
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.edge.id]
  subnets                    = aws_subnet.public[*].id
  drop_invalid_header_fields = true
  enable_deletion_protection = var.high_availability
}

resource "aws_lb_target_group" "web" {
  name        = "${local.name}-web"
  port        = 3000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main.id
  health_check { path = "/signin" }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.web.arn
  }
}
