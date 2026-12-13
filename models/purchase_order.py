# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PurchaseOrderTag(models.Model):
    _name = 'purchase.order.tag'
    _description = 'Purchase Order Tag'

    name = fields.Char(string='Tag Name', required=True, translate=True)
    color = fields.Integer(string='Color')

    _name_uniq = models.Constraint(
        'unique (name)',
        "Tag name already exists!"
    )


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    reason = fields.Char(
        string='Reason',
        tracking=True,
        help="Reason or justification for this purchase requisition/order."
    )
    tag = fields.Char(
        string='Tag',
        tracking=True,
        help="Classification tag for this purchase (e.g. Project, Office, Stock, Sales, Urgent)."
    )
    tag_ids = fields.Many2many(
        'purchase.order.tag',
        string='Tags',
        help="Select or create colored tags for this order."
    )

    # --- Department & Requester ---
    department_id = fields.Many2one(
        'hr.department',
        string='Department',
        compute='_compute_department_id',
        store=True,
        readonly=False,
        tracking=True,
    )
    is_service_purchase = fields.Boolean(
        string='Is Service Purchase',
        default=False,
        tracking=True,
        help="Check this if this purchase is for services. Shows service approvers and tracks as service request.",
    )

    # --- Approval & Budget Stages ---
    rfq_approval_state = fields.Selection(
        [
            ('draft', 'Draft RFQ'),
            ('budget_check', 'Budget Check Required'),
            ('po_accepted', 'Accepted'),
            ('manager_approval', 'Waiting Manager / PM / ODM Approval'),
            ('waiting_dgm', 'Waiting DGM Approval'),
            ('waiting_gm', 'Waiting GM Approval'),
            ('approved', 'Approved'),
        ],
        string='Approval & Budget Status',
        default='draft',
        tracking=True,
        copy=False,
    )
    required_approver_role = fields.Selection(
        [
            ('po', 'Purchase Officer'),
            ('dgm', 'Deputy General Manager (DGM)'),
            ('gm', 'General Manager (GM)'),
        ],
        string='Required Executive Approver',
        compute='_compute_required_approval_info',
        store=True,
        tracking=True,
    )
    required_approver_user_id = fields.Many2one(
        'res.users',
        string='Assigned Approver',
        compute='_compute_required_approval_info',
        store=True,
    )
    budget_checked_by_id = fields.Many2one('res.users', string='Budget Checked By', readonly=True, copy=False)
    budget_checked_date = fields.Date(string='Budget Check Date', readonly=True, copy=False)
    budget_check_notes = fields.Text(string='Budget Check Notes', copy=False)
    po_accepted_by_id = fields.Many2one('res.users', string='Purchase Officer Accepted By', readonly=True, copy=False)
    po_accepted_date = fields.Date(string='PO Acceptance Date', readonly=True, copy=False)
    manager_approved_by_id = fields.Many2one('res.users', string='Manager / PM / ODM Approved By', readonly=True, copy=False)
    dgm_approved_by_id = fields.Many2one('res.users', string='DGM Approved By', readonly=True, copy=False)
    gm_approved_by_id = fields.Many2one('res.users', string='GM Approved By', readonly=True, copy=False)

    @api.depends('amount_total', 'amount_total_cc', 'department_id', 'order_line.product_id', 'company_id')
    def _compute_required_approval_info(self):
        for order in self:
            tier, user = order._get_applicable_approval_tier_and_user()
            order.required_approver_role = tier
            order.required_approver_user_id = user

    @api.depends('user_id')
    def _compute_department_id(self):
        for order in self:
            if not order.department_id:
                employee = self.env['hr.employee'].search(
                    [('user_id', '=', order.user_id.id), ('company_id', '=', order.company_id.id)],
                    limit=1
                )
                if employee and employee.department_id:
                    order.department_id = employee.department_id
                else:
                    order.department_id = False

    def action_submit_for_budget_check(self):
        """Step 1 -> 2: Requester submits draft RFQ for Finance budget check."""
        for order in self:
            order.write({'rfq_approval_state': 'budget_check'})
            order.message_post(
                body=_("RFQ submitted for Finance Budget Check by %(user)s.",
                       user=self.env.user.display_name)
            )

    def _notify_approvers(self, users, summary, note):
        """Schedule approval activity notifications for the given res.users recordset."""
        self.ensure_one()
        for user in users:
            if user:
                self.activity_schedule(
                    'mail.mail_activity_data_todo',
                    user_id=user.id,
                    summary=summary,
                    note=note,
                )

    def _get_executive_approvers(self, role):
        """Return res.users for GM or DGM based on hr.job checkboxes (is_gm / is_dgm) and company settings."""
        self.ensure_one()
        users = self.env['res.users']
        if role == 'gm':
            jobs = self.env['hr.job'].search([('is_gm', '=', True)])
            if self.company_id.acme_gm_user_id:
                users |= self.company_id.acme_gm_user_id
        else:
            jobs = self.env['hr.job'].search([('is_dgm', '=', True)])
            if self.company_id.acme_dgm_user_id:
                users |= self.company_id.acme_dgm_user_id
        if jobs:
            employees = self.env['hr.employee'].search([
                ('job_id', 'in', jobs.ids),
                ('user_id', '!=', False),
            ])
            users |= employees.mapped('user_id')
        return users

    def action_confirm_budget(self):
        """Step 2 -> 3: Finance confirms budget check -> routes directly to Department Manager approval."""
        for order in self:
            if not self.env.user.has_group('account.group_account_manager') and not self.env.user.has_group('base.group_system'):
                raise UserError(_("Only System Administrators or Accounting Administrators can confirm the budget check."))
            order.write({
                'rfq_approval_state': 'manager_approval',
                'budget_checked_by_id': self.env.user.id,
                'budget_checked_date': fields.Date.today(),
            })
            mgr_user = order.department_id.manager_id.user_id
            if mgr_user:
                order._notify_approvers(
                    mgr_user,
                    _("Purchase Order %s: Department Manager Approval", order.name),
                    _("Budget verified by Finance (%s). Please review and approve.", self.env.user.display_name),
                )
            order.message_post(
                body=_("Budget verified and cleared by Finance (%(user)s). Sent to Department Manager%(mgr)s for approval.",
                       user=self.env.user.display_name,
                       mgr=f" ({mgr_user.display_name})" if mgr_user else "")
            )

    def action_po_accept(self):
        """Step 3 -> 4: Purchase Officer accepts quote -> forwards for Manager / PM / ODM approval."""
        for order in self:
            if not self.env.user.has_group('purchase.group_purchase_user') and not self.env.user.has_group('base.group_system'):
                raise UserError(_("Only Purchase Officers or Managers can accept the purchase request."))
            order.write({
                'rfq_approval_state': 'manager_approval',
                'po_accepted_by_id': self.env.user.id,
                'po_accepted_date': fields.Date.today(),
            })
            order.message_post(
                body=_("Accepted by Purchase Officer %(user)s. Forwarded for Manager / PM / ODM approval.",
                       user=self.env.user.display_name)
            )

    def action_manager_approve(self):
        """Step 4 -> 5/6: Manager / PM / ODM approves."""
        for order in self:
            order.write({
                'manager_approved_by_id': self.env.user.id,
            })
            required_tier = order._get_applicable_approval_tier()
            if required_tier == 'gm':
                order.write({'rfq_approval_state': 'waiting_gm'})
                gm_users = order._get_executive_approvers('gm')
                order._notify_approvers(
                    gm_users,
                    _("Purchase Order %s: GM Approval Required", order.name),
                    _("Approved by Manager %s. Routed to General Manager for final approval.", self.env.user.display_name),
                )
                order.message_post(
                    body=_(
                        "Approved by Manager / PM / ODM %(user)s. Routed to General Manager%(gm)s for executive confirmation based on limit.",
                        user=self.env.user.display_name,
                        gm=f" ({', '.join(gm_users.mapped('display_name'))})" if gm_users else "",
                    )
                )
            elif required_tier == 'dgm':
                order.write({'rfq_approval_state': 'waiting_dgm'})
                dgm_users = order._get_executive_approvers('dgm')
                order._notify_approvers(
                    dgm_users,
                    _("Purchase Order %s: DGM Approval Required", order.name),
                    _("Approved by Manager %s. Routed to Deputy General Manager for final approval.", self.env.user.display_name),
                )
                order.message_post(
                    body=_(
                        "Approved by Manager / PM / ODM %(user)s. Routed to Deputy General Manager%(dgm)s for executive confirmation based on limit.",
                        user=self.env.user.display_name,
                        dgm=f" ({', '.join(dgm_users.mapped('display_name'))})" if dgm_users else "",
                    )
                )
            else:
                # Within standard limit, confirm immediately
                order.write({'rfq_approval_state': 'approved'})
                order.message_post(
                    body=_("Approved by Manager / PM / ODM %(user)s. Within standard limit, order confirmed.",
                           user=self.env.user.display_name)
                )
                super(PurchaseOrder, order).button_confirm()

    def button_confirm(self):
        for order in self:
            if order.rfq_approval_state != 'approved':
                if order.rfq_approval_state == 'draft':
                    raise UserError(_("Please submit this RFQ for Budget Check first."))
                elif order.rfq_approval_state == 'budget_check':
                    raise UserError(_("Finance must confirm the Budget Check before proceeding."))
                elif order.rfq_approval_state == 'po_accepted':
                    raise UserError(_("Purchase Officer must review and accept the quotation first."))
                elif order.rfq_approval_state == 'manager_approval':
                    raise UserError(_("Waiting for Manager / PM / ODM approval."))
                elif order.rfq_approval_state in ('waiting_dgm', 'waiting_gm'):
                    raise UserError(_("This order requires executive approval (%s) based on the applied limit.", order.rfq_approval_state))
        return super().button_confirm()

    def _get_applicable_approval_tier_and_user(self):
        """Determine whether DGM or GM approval is required and who the approver is."""
        self.ensure_one()
        amount = self.amount_total_cc or self.amount_total or 0.0
        Limit = self.env['acme.purchase.approval.limit']

        product_cats = self.order_line.mapped('product_id.categ_id')
        domain = [('company_id', '=', self.company_id.id)]
        all_limits = Limit.search(domain, order="sequence, min_amount asc")

        matched_tier = 'po'
        matched_user = False
        for lim in all_limits:
            if lim.department_id and lim.department_id != self.department_id:
                continue
            if lim.category_id and lim.category_id not in product_cats:
                continue
            if amount >= lim.min_amount:
                if lim.max_amount <= 0 or amount <= lim.max_amount:
                    matched_tier = lim.approver_role
                    matched_user = lim.approver_user_id

        # Fallback to company-level DGM/GM limits if no matrix rule matched
        if matched_tier == 'po' and not all_limits:
            dgm_max = self.company_id.acme_dgm_max_amount
            if dgm_max > 0 and amount > dgm_max:
                matched_tier = 'gm'
            else:
                matched_tier = 'dgm'

        # Fallback to company level settings if specific user not set on limit
        if not matched_user:
            if matched_tier == 'dgm':
                matched_user = self.company_id.acme_dgm_user_id
            elif matched_tier == 'gm':
                matched_user = self.company_id.acme_gm_user_id

        return matched_tier, matched_user

    def _get_applicable_approval_tier(self):
        tier, _user = self._get_applicable_approval_tier_and_user()
        return tier

    def button_confirm(self):
        is_admin = self.env.user.has_group('base.group_system')
        for order in self:
            if is_admin:
                order.write({'rfq_approval_state': 'approved'})
                continue
            # If standard RFQ is not yet approved through budget
            if order.rfq_approval_state not in ('budget_approved', 'approved'):
                if order.rfq_approval_state == 'draft':
                    raise UserError(_("Please submit this RFQ for Manager Approval and Budget Check before confirming."))
                elif order.rfq_approval_state == 'manager_approval':
                    raise UserError(_("This RFQ is awaiting Manager Approval."))
                elif order.rfq_approval_state == 'budget_check':
                    raise UserError(_("This RFQ requires Finance to click 'Confirm Budget' before confirmation."))
                elif order.rfq_approval_state in ('waiting_dgm', 'waiting_gm'):
                    raise UserError(_("This Purchase Order is awaiting Executive Approval (%s).", order.rfq_approval_state))

            # Check tiered limits
            required_tier = order._get_applicable_approval_tier()
            if required_tier == 'gm' and order.rfq_approval_state != 'approved':
                order.write({'rfq_approval_state': 'waiting_gm'})
                gm_user = order.company_id.acme_gm_user_id
                order.message_post(
                    body=_(
                        "Order amount exceeds limit. Routed to General Manager%(gm)s for final approval.",
                        gm=f" ({gm_user.display_name})" if gm_user else "",
                    )
                )
                return True
            elif required_tier == 'dgm' and order.rfq_approval_state not in ('approved', 'waiting_gm'):
                order.write({'rfq_approval_state': 'waiting_dgm'})
                dgm_user = order.company_id.acme_dgm_user_id
                order.message_post(
                    body=_(
                        "Order amount exceeds limit. Routed to Deputy General Manager%(dgm)s for approval.",
                        dgm=f" ({dgm_user.display_name})" if dgm_user else "",
                    )
                )
                return True

            order.write({'rfq_approval_state': 'approved'})

        return super().button_confirm()

    def action_dgm_approve(self):
        """DGM approves the order and converts it to a Purchase Order."""
        for order in self:
            order.write({
                'rfq_approval_state': 'approved',
                'dgm_approved_by_id': self.env.user.id,
            })
            order.activity_ids.filtered(lambda a: a.activity_type_id == self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)).action_feedback(feedback=_("Approved by DGM"))
            order.message_post(body=_("Approved by DGM %(user)s. Order confirmed.", user=self.env.user.display_name))
            super(PurchaseOrder, order).button_confirm()

    def action_gm_approve(self):
        """GM approves the order and converts it to a Purchase Order."""
        for order in self:
            order.write({
                'rfq_approval_state': 'approved',
                'gm_approved_by_id': self.env.user.id,
            })
            order.activity_ids.filtered(lambda a: a.activity_type_id == self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)).action_feedback(feedback=_("Approved by GM"))
            order.message_post(body=_("Approved by General Manager %(user)s. Order confirmed.", user=self.env.user.display_name))
            super(PurchaseOrder, order).button_confirm()


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    lead_time = fields.Char(
        string='Lead Time',
        help="Vendor delivery lead time (e.g. 5 Days, 2 Weeks, Immediate)."
    )

    @api.onchange('product_id')
    def _onchange_product_id_set_lead_time(self):
        """Automatically suggest vendor lead time from product supplierinfo if available."""
        if self.product_id and self.order_id.partner_id and not self.lead_time:
            seller = self.product_id._select_seller(
                partner_id=self.order_id.partner_id,
                quantity=self.product_qty or 1.0,
                date=self.order_id.date_order and self.order_id.date_order.date(),
                uom_id=self.product_uom_id,
            )
            if seller and seller.delay:
                self.lead_time = f"{seller.delay} Days"
