output "address" {
  description = "Point the host name of the certificate here."
  value       = aws_lb.main.dns_name
}

output "setup_command" {
  description = "Run once after the first apply, and after each release that changes the schema."
  value = join(" ", [
    "aws ecs run-task --launch-type FARGATE --cluster", aws_ecs_cluster.main.name,
    "--task-definition", aws_ecs_task_definition.main["setup"].family,
    "--network-configuration",
    "'awsvpcConfiguration={subnets=[${join(",", aws_subnet.app[*].id)}],securityGroups=[${aws_security_group.app.id}]}'",
  ])
}
