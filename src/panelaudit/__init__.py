"""PanelAudit: transparent structural checks for entity/period datasets."""

from .core import AuditReport, Issue, audit_rows

__version__ = "0.1.0"
__all__ = ["AuditReport", "Issue", "audit_rows", "__version__"]
