"""Workspace member roles, as minihands-integrations names them."""

from enum import StrEnum


class TenantRole(StrEnum):
    owner = "owner"
    admin = "admin"
    user = "user"
    viewer = "viewer"
