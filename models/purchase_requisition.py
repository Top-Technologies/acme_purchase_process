# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PurchaseRequisition(models.Model):
    _inherit = "purchase.requisition"

    requester_id = fields.Many2one(
        "hr.employee",
        string="Requester Employee",
        default=lambda self: self.env.user.employee_id,
        tracking=True,
    )
    department_id = fields.Many2one(
        "hr.department",
        string="Department",
        related="requester_id.department_id",
        store=True,
        readonly=False,
    )
    approval_state = fields.Selection(
        [
            ("draft", "Draft"),
            ("manager_approval", "Department Manager Approval"),
            ("waiting_executive", "GM / DGM Approval"),
            ("approved", "Approved"),
        ],
        string="Approval Status",
        default="draft",
        copy=False,
        tracking=True,
    )

    def _notify_users(self, users, summary, note):
        self.ensure_one()
        for user in users:
            if user:
                self.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=user.id,
                    summary=summary,
                    note=note,
                )

    def _get_gm_dgm_users(self):
        self.ensure_one()
        users = self.env["res.users"]
        jobs = self.env["hr.job"].search(["|", ("is_gm", "=", True), ("is_dgm", "=", True)])
        if jobs:
            employees = self.env["hr.employee"].search([
                ("job_id", "in", jobs.ids),
                ("user_id", "!=", False),
            ])
            users |= employees.mapped("user_id")
        if self.company_id.acme_gm_user_id:
            users |= self.company_id.acme_gm_user_id
        if self.company_id.acme_dgm_user_id:
            users |= self.company_id.acme_dgm_user_id
        return users

    def action_submit_for_approval(self):
        for req in self:
            if not req.requester_id:
                raise UserError(_("Please select a Requester Employee before submitting for approval."))
            req.write({"approval_state": "manager_approval"})
            mgr_user = req.department_id.manager_id.user_id
            if mgr_user:
                req._notify_users(
                    mgr_user,
                    _("Purchase Agreement %s: Department Manager Approval", req.name),
                    _("Submitted by %s. Please review and approve.", req.requester_id.name),
                )
            req.message_post(
                body=_(
                    "Purchase Agreement submitted for Department Manager%(mgr)s approval by %(user)s.",
                    mgr=f" ({mgr_user.display_name})" if mgr_user else "",
                    user=self.env.user.display_name,
                )
            )

    def action_manager_approve(self):
        for req in self:
            req.write({"approval_state": "waiting_executive"})
            req.activity_ids.filtered(
                lambda a: a.activity_type_id == self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
            ).action_feedback(feedback=_("Approved by Department Manager"))
            exec_users = req._get_gm_dgm_users()
            if exec_users:
                req._notify_users(
                    exec_users,
                    _("Purchase Agreement %s: GM / DGM Approval", req.name),
                    _("Approved by Department Manager %s. Please review and approve.", self.env.user.display_name),
                )
            req.message_post(
                body=_(
                    "Approved by Department Manager %(user)s. Sent to GM / DGM%(execs)s for final approval.",
                    user=self.env.user.display_name,
                    execs=f" ({', '.join(exec_users.mapped('display_name'))})" if exec_users else "",
                )
            )

    def action_executive_approve(self):
        for req in self:
            req.write({"approval_state": "approved"})
            req.activity_ids.filtered(
                lambda a: a.activity_type_id == self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
            ).action_feedback(feedback=_("Approved by GM / DGM"))
            super(PurchaseRequisition, req).action_confirm()

            # Create Quotation (PO) with is_service_purchase enabled
            order_lines = []
            for line in req.line_ids:
                order_lines.append((0, 0, {
                    "product_id": line.product_id.id,
                    "name": line.product_description_variants or line.product_id.display_name,
                    "product_qty": line.product_qty or 1.0,
                    "product_uom_id": line.product_uom_id.id,
                    "price_unit": line.price_unit,
                }))
            po_vals = {
                "requisition_id": req.id,
                "partner_id": req.vendor_id.id if req.vendor_id else False,
                "company_id": req.company_id.id,
                "currency_id": req.currency_id.id,
                "department_id": req.department_id.id if req.department_id else False,
                "is_service_purchase": True,
                "origin": req.name,
                "order_line": order_lines,
            }
            po = self.env["purchase.order"].create(po_vals)
            req.message_post(
                body=_(
                    "Approved by %(user)s. Agreement confirmed and Quotation %(po)s created with Service Purchase enabled.",
                    user=self.env.user.display_name,
                    po=po.name,
                )
            )

    def action_confirm(self):
        for req in self:
            if req.approval_state != "approved":
                raise UserError(_("Purchase Agreement must be approved by Department Manager and GM/DGM before confirming."))
        return super().action_confirm()
