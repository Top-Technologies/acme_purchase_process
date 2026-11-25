# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AcmePurchaseApprovalLimit(models.Model):
    _name = "acme.purchase.approval.limit"
    _description = "Purchase Approval Limit Matrix"
    _order = "sequence, min_amount asc"

    name = fields.Char(string="Tier Description", required=True)
    sequence = fields.Integer(string="Sequence", default=10)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        related="company_id.currency_id",
        string="Currency",
        readonly=True,
    )
    department_id = fields.Many2one(
        "hr.department",
        string="Department",
        help="Applies only to this department if set; otherwise company-wide.",
    )
    category_id = fields.Many2one(
        "product.category",
        string="Purchase / Product Category",
        help="Applies only to this product category if set; otherwise across all categories.",
    )
    min_amount = fields.Monetary(
        string="Minimum Amount",
        currency_field="currency_id",
        required=True,
        default=0.0,
    )
    max_amount = fields.Monetary(
        string="Maximum Amount",
        currency_field="currency_id",
        help="Maximum threshold for this tier. Set to 0.0 for unlimited.",
        default=0.0,
    )
    approver_role = fields.Selection(
        [
            ("po", "Purchase Officer / Buyer"),
            ("dgm", "Deputy General Manager (DGM)"),
            ("gm", "General Manager (GM)"),
        ],
        string="Required Approver Role",
        required=True,
        default="po",
    )
    approver_user_id = fields.Many2one(
        "res.users",
        string="Specific Approver (Optional)",
        help="Optionally assign a specific user. If blank, routes to company DGM/GM or Purchase Officers.",
    )

    @api.constrains("min_amount", "max_amount")
    def _check_amounts(self):
        for rec in self:
            if rec.max_amount > 0 and rec.max_amount < rec.min_amount:
                raise ValidationError(_("Maximum amount cannot be less than Minimum amount."))
