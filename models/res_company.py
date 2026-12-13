# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    acme_dgm_user_id = fields.Many2one(
        "res.users",
        string="Deputy General Manager",
        help="User who acts as DGM approver for Service Purchase requests and Tiered Purchase Orders.",
    )
    acme_gm_user_id = fields.Many2one(
        "res.users",
        string="General Manager",
        help="User who acts as GM approver for high-value Purchase Orders.",
    )
    acme_dgm_min_amount = fields.Monetary(
        string="DGM Minimum Approval Amount",
        currency_field="currency_id",
        default=1000000.0,
        help="Minimum order amount that requires DGM approval.",
    )
    acme_dgm_max_amount = fields.Monetary(
        string="DGM Maximum Approval Amount (GM Threshold)",
        currency_field="currency_id",
        default=10000000.0,
        help="Orders above this amount require GM approval; orders between DGM Minimum and this amount require DGM approval.",
    )
