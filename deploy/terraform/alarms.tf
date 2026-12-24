locals {
  alarm_actions = var.alarm_topic_arn == "" ? [] : [var.alarm_topic_arn]
  # Counted from the JSON logs.
  log_alarms = {
    dead-letters = "{ $.outcome = \"dead_letter\" }"
    errors       = "{ $.level = \"ERROR\" }"
  }
}

resource "aws_cloudwatch_log_metric_filter" "main" {
  for_each       = local.log_alarms
  name           = "${local.name}-${each.key}"
  log_group_name = aws_cloudwatch_log_group.main.name
  pattern        = each.value
  metric_transformation {
    name      = each.key
    namespace = "AITP/${var.environment}"
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "logs" {
  for_each            = local.log_alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = "AITP/${var.environment}"
  metric_name         = each.key
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
}

resource "aws_cloudwatch_metric_alarm" "no_worker" {
  alarm_name          = "${local.name}-worker-stopped"
  namespace           = "ECS/ContainerInsights"
  metric_name         = "RunningTaskCount"
  dimensions          = { ClusterName = aws_ecs_cluster.main.name, ServiceName = "worker" }
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = local.alarm_actions
}
