# -*- coding: utf-8 -*-
from odoo import _, api, Command, fields, models
from odoo.exceptions import AccessError, UserError

MINOR_PURCHASE_LIMIT = 10000.0


class AcmeMinorPurchaseRequest(models.Model):
    _name = "acme.minor.purchase.request"
    _description = "Minor Purchase Request"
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
        compute="_compute_employee",
        store=True,
        readonly=True,
        string="Department",
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    currency_id = fields.Many2one(
        related="company_id.currency_id", readonly=True, store=True
    )
    request_date = fields.Date(default=fields.Date.today, required=True)
    purpose_note = fields.Text(
        string="Purchase Justification",
        help="Explain why this purchase is needed.",
    )
    line_ids = fields.One2many(
        "acme.minor.purchase.request.line", "request_id", copy=True
    )
    amount_total = fields.Monetary(
        string="Total Amount",
        compute="_compute_amount_total",
        store=True,
        currency_field="currency_id",
        tracking=True,
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("submitted", "Submitted"),
            ("manager_approved", "Manager Approved"),
            ("supply_checked", "Supply Checked"),
            ("finance_approved", "Finance Approved"),
            ("disbursed", "Cash Disbursed"),
            ("receipts_submitted", "Receipts Submitted"),
            ("reconciled", "Reconciled & Closed"),
            ("rejected", "Rejected"),
        ],
        default="draft",
        required=True,
        tracking=True,
        copy=False,
    )
    custodian_id = fields.Many2one(
        "res.users",
        string="Responsible Buyer / Custodian",
        tracking=True,
        help="Person responsible for receiving the cash advance, purchasing the items, and submitting receipts.",
    )
    disbursed_amount = fields.Monetary(
        string="Disbursed Amount",
        currency_field="currency_id",
        tracking=True,
        copy=False,
    )
    disbursed_date = fields.Date(string="Disbursement Date", copy=False)
    disbursed_by_id = fields.Many2one("res.users", string="Disbursed By", copy=False)
    actual_spent_amount = fields.Monetary(
        string="Actual Spent Amount",
        currency_field="currency_id",
        tracking=True,
        copy=False,
    )
    cash_returned_amount = fields.Monetary(
        string="Cash Returned",
        compute="_compute_cash_returned",
        store=True,
        currency_field="currency_id",
        help="Remaining money returned to Finance (Disbursed Amount - Actual Spent Amount).",
    )
    settlement_notes = fields.Text(string="Settlement Notes", copy=False)
    receipt_attachment_ids = fields.Many2many(
        "ir.attachment",
        "minor_purchase_receipt_rel",
        "request_id",
        "attachment_id",
        string="Purchase Receipts / Invoices",
        help="Upload scanned receipts, cash invoices, or vendor delivery receipts.",
    )
    immediate_manager_id = fields.Many2one("res.users", readonly=True, copy=False, tracking=True)
    supply_approver_id = fields.Many2one("res.users", readonly=True, copy=False)
    finance_approver_id = fields.Many2one("res.users", readonly=True, copy=False)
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
            rec.department_id = employee.department_id if employee else False

    @api.depends("disbursed_amount", "actual_spent_amount")
    def _compute_cash_returned(self):
        for rec in self:
            if rec.disbursed_amount:
                rec.cash_returned_amount = max(0.0, rec.disbursed_amount - (rec.actual_spent_amount or 0.0))
            else:
                rec.cash_returned_amount = 0.0

    @api.depends("line_ids.subtotal")
    def _compute_amount_total(self):
        for rec in self:
            rec.amount_total = sum(rec.line_ids.mapped("subtotal"))

    # -------------------------------------------------------------------------
    # Constraints
    # -------------------------------------------------------------------------

    @api.constrains("amount_total")
    def _check_minor_limit(self):
        for rec in self:
            if rec.amount_total >= MINOR_PURCHASE_LIMIT:
                raise UserError(
                    _(
                        "Minor Purchase total (%(amount)s) must be below %(limit)s ETB. "
                        "Requests at or above this threshold are not minor purchases.",
                        amount=rec.amount_total,
                        limit=MINOR_PURCHASE_LIMIT,
                    )
                )

    # -------------------------------------------------------------------------
    # ORM
    # -------------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("acme.minor.purchase.request") or "New"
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
            if not rec.line_ids:
                raise UserError(_("Add at least one item line before submitting."))
            if rec.amount_total >= MINOR_PURCHASE_LIMIT:
                raise UserError(
                    _(
                        "Total amount %(amount)s ETB is not a minor purchase (must be below %(limit)s ETB).",
                        amount=rec.amount_total,
                        limit=MINOR_PURCHASE_LIMIT,
                    )
                )
            # --- Find immediate manager from HR employee hierarchy ---
            employee = rec.employee_id
            if not employee:
                raise UserError(
                    _(
                        "No employee record found for %(user)s. "
                        "Create an employee linked to this user first.",
                        user=rec.requester_id.display_name,
                    )
                )
            immediate_manager = employee.parent_id.user_id if employee.parent_id else self.env["res.users"]
            if not immediate_manager:
                raise UserError(
                    _(
                        "%(employee)s has no immediate manager set in Employees. "
                        "Set the Manager field on the employee record.",
                        employee=employee.display_name,
                    )
                )
            # --- Find Supply Service approver (stock manager group) ---
            supply_group = self.env.ref("stock.group_stock_manager")
            supply_users = (supply_group.user_ids | supply_group.all_user_ids).filtered(
                lambda u: u.company_ids & rec.company_id and u != immediate_manager
            )
            supply_approver = supply_users[:1]
            if not supply_approver:
                # If no other user, fallback to any stock manager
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

            # --- Find Finance approver (account manager group) ---
            finance_group = self.env.ref("account.group_account_manager")
            finance_users = (finance_group.user_ids | finance_group.all_user_ids).filtered(
                lambda u: u.company_ids & rec.company_id and u != immediate_manager and u != supply_approver
            )
            finance_approver = finance_users[:1]
            if not finance_approver:
                # Fallback to any account manager not equal to previous approver if possible
                finance_users_all = (finance_group.user_ids | finance_group.all_user_ids).filtered(
                    lambda u: u.company_ids & rec.company_id
                )
                finance_approver = finance_users_all[:1]
            if not finance_approver:
                raise UserError(
                    _(
                        "No Finance manager found (account.group_account_manager). "
                        "Assign the role in Settings → Users."
                    )
                )

            # Build list of unique approvers in order
            unique_approvers = []
            for user, role in (
                (immediate_manager, _("Immediate Manager")),
                (supply_approver, _("Supply Service Manager")),
                (finance_approver, _("Finance Manager")),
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

            # --- Create or Reuse Approval Request ---
            category = self.env.ref("acme_purchase_process.approval_category_minor_purchase")
            approval = rec.approval_request_id
            if not approval:
                approval = self.env["approval.request"].create(
                    {
                        "name": _("Minor Purchase: %(name)s", name=rec.name),
                        "category_id": category.id,
                        "request_owner_id": rec.requester_id.id,
                        "acme_minor_purchase_id": rec.id,
                    }
                )
            # Remove any existing approvers and add the fresh unique list
            approval.approver_ids.unlink()
            approver_commands = []
            for idx, app_user in enumerate(unique_approvers):
                approver_commands.append(
                    Command.create(
                        {"user_id": app_user.id, "sequence": (idx + 1) * 10, "required": True}
                    )
                )
            approval.write({"approver_ids": approver_commands})
            if approval.request_status == "new":
                approval.action_confirm()
            rec.write(
                {
                    "state": "submitted",
                    "immediate_manager_id": immediate_manager.id,
                    "supply_approver_id": supply_approver.id,
                    "finance_approver_id": finance_approver.id,
                    "approval_request_id": approval.id,
                }
            )
            rec.message_post(
                body=_(
                    "Submitted for sequential approval: "
                    "%(mgr)s (Immediate Manager) → %(supply)s (Supply Service) → %(finance)s (Finance).",
                    mgr=immediate_manager.display_name,
                    supply=supply_approver.display_name,
                    finance=finance_approver.display_name,
                )
            )

    def action_disburse_cash(self):
        """Called by Finance / Cashier when approved funds are handed to the Custodian."""
        for rec in self:
            if rec.state != "finance_approved":
                raise UserError(_("Cash can only be disbursed after Finance has approved the request."))
            if not rec.custodian_id:
                raise UserError(_("Please assign a Responsible Buyer / Custodian before disbursing funds."))
            rec.write({
                "state": "disbursed",
                "disbursed_amount": rec.amount_total,
                "disbursed_date": fields.Date.today(),
                "disbursed_by_id": self.env.user.id,
            })
            rec.message_post(
                body=_(
                    "Cash advance of %(amount)s %(curr)s disbursed to %(custodian)s by %(by)s.",
                    amount=rec.amount_total,
                    curr=rec.currency_id.name,
                    custodian=rec.custodian_id.display_name,
                    by=self.env.user.display_name,
                )
            )

    def action_submit_receipts(self):
        """Called by Custodian / Requester after making the purchase to submit proof."""
        for rec in self:
            if rec.state != "disbursed":
                raise UserError(_("Receipts can only be submitted after cash has been disbursed."))
            if not rec.receipt_attachment_ids:
                raise UserError(_("Please attach purchase receipts or invoices before submitting settlement."))
            if rec.actual_spent_amount <= 0:
                raise UserError(_("Please enter the actual amount spent."))
            rec.write({"state": "receipts_submitted"})
            rec.message_post(
                body=_(
                    "Settlement submitted by %(user)s. "
                    "Actual Spent: %(spent)s %(curr)s | Cash Returned: %(ret)s %(curr)s.",
                    user=self.env.user.display_name,
                    spent=rec.actual_spent_amount,
                    curr=rec.currency_id.name,
                    ret=rec.cash_returned_amount,
                )
            )

    def action_reconcile_and_close(self):
        """Called by Finance to verify receipts and confirm receipt of unused cash."""
        for rec in self:
            if rec.state != "receipts_submitted":
                raise UserError(_("Only requests with submitted receipts can be reconciled."))
            rec.write({"state": "reconciled"})
            rec.message_post(
                body=_(
                    "Settlement verified and reconciled by %(user)s. Request closed.",
                    user=self.env.user.display_name,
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
                    "immediate_manager_id": False,
                    "supply_approver_id": False,
                    "finance_approver_id": False,
                    "approval_request_id": False,
                    "refusal_reason": False,
                }
            )


class AcmeMinorPurchaseRequestLine(models.Model):
    _name = "acme.minor.purchase.request.line"
    _description = "Minor Purchase Request Line"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    request_id = fields.Many2one(
        "acme.minor.purchase.request", required=True, ondelete="cascade", index=True
    )
    requester_id = fields.Many2one(
        related="request_id.requester_id", store=True, readonly=True
    )
    currency_id = fields.Many2one(
        related="request_id.currency_id", readonly=True
    )
    description = fields.Char(string="Item / Service Description", required=True)
    qty = fields.Float(string="Qty", default=1.0, required=True)
    unit_price = fields.Monetary(
        string="Unit Price", currency_field="currency_id", required=True
    )
    subtotal = fields.Monetary(
        string="Subtotal",
        compute="_compute_subtotal",
        store=True,
        currency_field="currency_id",
    )

    @api.depends("qty", "unit_price")
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.unit_price
