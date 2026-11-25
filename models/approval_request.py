# -*- coding: utf-8 -*-
from odoo import _, fields, models


class ApprovalRequest(models.Model):
    _inherit = "approval.request"

    acme_minor_purchase_id = fields.Many2one(
        "acme.minor.purchase.request",
        string="Minor Purchase Request",
        readonly=True,
        copy=False,
        index=True,
    )
    acme_service_purchase_id = fields.Many2one(
        "acme.service.purchase.request",
        string="Service Purchase Request",
        readonly=True,
        copy=False,
        index=True,
    )

    # -------------------------------------------------------------------------
    # Approval callbacks — update the linked request state on each step
    # -------------------------------------------------------------------------

    def action_approve(self, approver=None):
        result = super().action_approve(approver=approver)

        for request in self.filtered("acme_minor_purchase_id"):
            rec = request.acme_minor_purchase_id
            approved_lines = request.approver_ids.filtered(
                lambda l: l.status == "approved"
            ).sorted("sequence")
            if any(l.sequence <= 10 for l in approved_lines):
                if rec.state == "submitted":
                    rec.write({"state": "manager_approved"})
                    rec.message_post(body=_("Immediate Manager approved."))
            if any(l.sequence <= 20 for l in approved_lines) and all(
                l.status == "approved" for l in approved_lines.filtered(lambda l: l.sequence <= 20)
            ):
                if rec.state in ("submitted", "manager_approved"):
                    rec.write({"state": "supply_checked"})
                    rec.message_post(body=_("Supply Service check completed."))
            if request.request_status == "approved":
                if rec.state in ("submitted", "manager_approved", "supply_checked"):
                    rec.write({"state": "finance_approved"})
                    rec.message_post(body=_("Finance approved. Minor Purchase request fully approved."))

        for request in self.filtered("acme_service_purchase_id"):
            rec = request.acme_service_purchase_id
            approved_lines = request.approver_ids.filtered(
                lambda l: l.status == "approved"
            ).sorted("sequence")
            if any(l.sequence <= 10 for l in approved_lines):
                if rec.state == "submitted":
                    rec.write({"state": "dept_approved"})
                    rec.message_post(body=_("Department Manager approved."))
            if any(l.sequence <= 20 for l in approved_lines) and all(
                l.status == "approved" for l in approved_lines.filtered(lambda l: l.sequence <= 20)
            ):
                if rec.state in ("submitted", "dept_approved"):
                    rec.write({"state": "supply_checked"})
                    rec.message_post(body=_("Supply Service check completed."))
            if request.request_status == "approved":
                if rec.state in ("submitted", "dept_approved", "supply_checked"):
                    rec.write({"state": "dgm_approved"})
                    rec.message_post(body=_("DGM authorized. Service Purchase request fully approved."))

        return result

    def action_refuse(self, approver=None):
        result = super().action_refuse(approver=approver)

        for request in self.filtered("acme_minor_purchase_id"):
            rec = request.acme_minor_purchase_id
            refuser = self.env.user
            reason = _("Refused by %(user)s in Approvals.", user=refuser.display_name)
            if rec.state not in ("finance_approved", "rejected"):
                rec.write({"state": "rejected", "refusal_reason": reason})
                rec.message_post(body=reason)

        for request in self.filtered("acme_service_purchase_id"):
            rec = request.acme_service_purchase_id
            refuser = self.env.user
            reason = _("Refused by %(user)s in Approvals.", user=refuser.display_name)
            if rec.state not in ("dgm_approved", "rejected"):
                rec.write({"state": "rejected", "refusal_reason": reason})
                rec.message_post(body=reason)

        return result
