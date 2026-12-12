variable "aws_region" {
  description = "Region the provider pretends to be in. LocalStack accepts any."
  type        = string
  default     = "us-east-1"
}

variable "localstack_endpoint" {
  description = "LocalStack edge endpoint. Inside Docker Compose this is http://localstack:4566."
  type        = string
  default     = "http://localhost:4566"
}

variable "name" {
  type = string
}

variable "environment" {
  type = string
}

variable "team" {
  type = string
}

variable "size" {
  type = string
}

variable "engine_version" {
  type    = string
  default = "16"
}

variable "tags" {
  type    = map(string)
  default = {}
}
