# -*- coding: utf-8 -*-
from odoo import _, api, Command, fields, models
from odoo.exceptions import AccessError, UserError


class AcmeServicePurchaseRequest(models.Model):
    _name = "acme.service.purchase.request"
    _description = "Service Purchase Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc, id desc"

    name = fields.Char(default="New", required=True, copy=False, tracking=True)
    requester_id = fields.Many2one(
        "res.users", required=True, default=lambda self: self.env.user, tracking=True
    )
    employee_id = fields.Many2one(
        "hr.employee",
        compute="_compute_employee",
        store=True,
        readonly=True,
    )
    department_id = fields.Many2one(
        "hr.department",
        string="Department",
        required=True,
        check_company=True,
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    currency_id = fields.Many2one(
        related="company_id.currency_id", readonly=True, store=True
    )
    request_date = fields.Date(default=fields.Date.today, required=True)
    purpose = fields.Selection(
        [("internal", "Internal Use"), ("project", "Project")],
        required=True,
        default="internal",
        tracking=True,
    )
    project_id = fields.Many2one(
        "project.project",
        check_company=True,
        help="Linked project, required when purpose is Project.",
    )
    service_description = fields.Text(
        string="Scope of Service",
        required=True,
        help="Describe the service to be procured.",
    )
    estimated_budget = fields.Monetary(
        string="Estimated Budget",
        currency_field="currency_id",
        tracking=True,
    )
    vendor_id = fields.Many2one(
        "res.partner",
        domain="[('supplier_rank', '>', 0)]",
        string="Suggested Vendor",
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "acme_service_purchase_attachment_rel",
        "request_id",
        "attachment_id",
        string="Attachments",
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("submitted", "Submitted"),
            ("dept_approved", "Dept. Manager Approved"),
            ("supply_checked", "Supply Checked"),
            ("dgm_approved", "DGM Approved"),
            ("rejected", "Rejected"),
        ],
        default="draft",
        required=True,
        tracking=True,
        copy=False,
    )
    department_manager_id = fields.Many2one("res.users", readonly=True, copy=False, tracking=True)
    supply_approver_id = fields.Many2one("res.users", readonly=True, copy=False)
    dgm_approver_id = fields.Many2one("res.users", readonly=True, copy=False)
    approval_request_id = fields.Many2one(
        "approval.request", string="Approval", readonly=True, copy=False, index=True
    )
    refusal_reason = fields.Text(readonly=True, copy=False)

    # -------------------------------------------------------------------------
    # Computed
    # -------------------------------------------------------------------------

    @api.depends("requester_id")
    def _compute_employee(self):
        for rec in self:
            employee = self.env["hr.employee"].search(
                [("user_id", "=", rec.requester_id.id), ("company_id", "=", rec.company_id.id)],
                limit=1,
            )
            rec.employee_id = employee

    @api.onchange("requester_id")
    def _onchange_requester_department(self):
        for rec in self:
            if rec.requester_id:
                employee = self.env["hr.employee"].search(
                    [("user_id", "=", rec.requester_id.id)], limit=1
                )
                if employee and employee.department_id:
                    rec.department_id = employee.department_id

    @api.onchange("purpose")
    def _onchange_purpose(self):
        for rec in self:
            if rec.purpose != "project":
                rec.project_id = False

    # -------------------------------------------------------------------------
    # ORM
    # -------------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("acme.service.purchase.request") or "New"
                )
        return super().create(vals_list)

    # -------------------------------------------------------------------------
    # Actions
    # -------------------------------------------------------------------------

    def action_submit(self):
        for rec in self:
            if rec.requester_id != self.env.user and not self.env.user.has_group(
                "stock.group_stock_manager"
            ):
                raise AccessError(_("Only the requester can submit this request."))
            if rec.state != "draft":
                raise UserError(_("Only a draft request can be submitted."))
            if not rec.service_description:
                raise UserError(_("Describe the scope of service before submitting."))
            if not rec.department_id:
                raise UserError(_("Select the requesting department before submitting."))
            if rec.purpose == "project" and not rec.project_id:
                raise UserError(_("Select a project when the purpose is Project."))

            # --- Department Manager ---
            dept_manager = rec.department_id.manager_id.user_id
            if not dept_manager:
                raise UserError(
                    _(
                        "Department %(dept)s has no manager set. "
                        "Set the Manager in Employees → Configuration → Departments.",
                        dept=rec.department_id.display_name,
                    )
                )

            # --- Supply Service approver ---
            supply_group = self.env.ref("stock.group_stock_manager")
            supply_users = (supply_group.user_ids | supply_group.all_user_ids).filtered(
                lambda u: u.company_ids & rec.company_id and u != dept_manager
            )
            supply_approver = supply_users[:1]
            if not supply_approver:
                supply_users_all = (supply_group.user_ids | supply_group.all_user_ids).filtered(
                    lambda u: u.company_ids & rec.company_id
                )
                supply_approver = supply_users_all[:1]
            if not supply_approver:
                raise UserError(
                    _(
                        "No Supply Service manager found (stock.group_stock_manager). "
                        "Assign the role in Settings → Users."
                    )
                )

            # --- DGM approver (from company setting) ---
            dgm_approver = rec.company_id.acme_dgm_user_id
            if not dgm_approver:
                raise UserError(
                    _(
                        "No Deputy General Manager configured. "
                        "Go to Settings → General Settings → ACME Procurement and set the DGM user."
                    )
                )

            # Build list of unique approvers in order
            unique_approvers = []
            for user, role in (
                (dept_manager, _("Department Manager")),
                (supply_approver, _("Supply Service Manager")),
                (dgm_approver, _("Deputy General Manager")),
            ):
                if user not in unique_approvers:
                    unique_approvers.append(user)

            # Validate all approvers are in approvals group
            for user in unique_approvers:
                if not user.has_group("approvals.group_approval_user"):
                    raise UserError(
                        _(
                            "%(person)s must have the Approvals User role "
                            "(Settings → Users).",
                            person=user.display_name,
                        )
                    )

            # --- Create Approval Request ---
            category = self.env.ref("acme_purchase_process.approval_category_service_purchase")
            approval = self.env["approval.request"].create(
                {
                    "name": _("Service Purchase: %(name)s", name=rec.name),
                    "category_id": category.id,
                    "request_owner_id": rec.requester_id.id,
                    "acme_service_purchase_id": rec.id,
                }
            )
            approver_commands = [Command.clear()]
            for idx, app_user in enumerate(unique_approvers):
                approver_commands.append(
                    Command.create(
                        {"user_id": app_user.id, "sequence": (idx + 1) * 10, "required": True}
                    )
                )
            approval.write({"approver_ids": approver_commands})
            approval.action_confirm()
            rec.write(
                {
                    "state": "submitted",
                    "department_manager_id": dept_manager.id,
                    "supply_approver_id": supply_approver.id,
                    "dgm_approver_id": dgm_approver.id,
                    "approval_request_id": approval.id,
                }
            )
            rec.message_post(
                body=_(
                    "Submitted for sequential approval: "
                    "%(dm)s (Dept. Manager) → %(supply)s (Supply Service) → %(dgm)s (DGM).",
                    dm=dept_manager.display_name,
                    supply=supply_approver.display_name,
                    dgm=dgm_approver.display_name,
                )
            )

    def action_open_approval(self):
        self.ensure_one()
        if not self.approval_request_id:
            raise UserError(_("This request has not been submitted yet."))
        return {
            "type": "ir.actions.act_window",
            "res_model": "approval.request",
            "view_mode": "form",
            "res_id": self.approval_request_id.id,
            "target": "current",
        }

    def action_reset_to_draft(self):
        for rec in self:
            if rec.state != "rejected":
                raise UserError(_("Only rejected requests can be reset to draft."))
            rec.write(
                {
                    "state": "draft",
                    "department_manager_id": False,
                    "supply_approver_id": False,
                    "dgm_approver_id": False,
                    "approval_request_id": False,
                    "refusal_reason": False,
                }
            )
