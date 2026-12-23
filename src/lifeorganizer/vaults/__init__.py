"""Obsidian vault generation and sync."""

from lifeorganizer.vaults.service import (
    VaultError,
    maybe_sync_auto_vaults,
    rebuild_vault,
    sync_auto_vaults,
)

__all__ = [
    "VaultError",
    "maybe_sync_auto_vaults",
    "rebuild_vault",
    "sync_auto_vaults",
]
