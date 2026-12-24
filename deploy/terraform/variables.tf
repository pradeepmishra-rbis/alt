variable "region" {
  type    = string
  default = "us-east-1"
}

variable "environment" {
  type    = string
  default = "demo"
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "backend_image" {
  description = "Backend image, by digest."
  type        = string
  validation {
    condition     = strcontains(var.backend_image, "@sha256:")
    error_message = "Name the image by digest so that a deployment cannot change underneath you."
  }
}

variable "web_image" {
  description = "Web image, by digest."
  type        = string
  validation {
    condition     = strcontains(var.web_image, "@sha256:")
    error_message = "Name the image by digest so that a deployment cannot change underneath you."
  }
}

variable "certificate_arn" {
  description = "ACM certificate for the public host name."
  type        = string
}

variable "allowed_cidrs" {
  description = "Networks that may open the demonstration. Sign-in is by persona, so keep this narrow."
  type        = list(string)
  validation {
    condition     = !contains(var.allowed_cidrs, "0.0.0.0/0")
    error_message = "The demonstration has no real sign-in and must not be open to the internet."
  }
}

variable "secrets_version" {
  description = "Raise by one to generate and apply new passwords."
  type        = number
  default     = 1
}

variable "high_availability" {
  description = "Standby database, a NAT gateway in each zone, and deletion protection."
  type        = bool
  default     = false
}

variable "alarm_topic_arn" {
  description = "SNS topic for alarms. Empty means alarms are visible but notify nobody."
  type        = string
  default     = ""
}
