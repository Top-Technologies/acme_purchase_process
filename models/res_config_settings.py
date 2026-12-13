# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    acme_dgm_user_id = fields.Many2one(
        "res.users",
        related="company_id.acme_dgm_user_id",
        string="Deputy General Manager",
        readonly=False,
        help="Approves Service Purchase requests and Tier 2 Purchase Orders.",
    )
    acme_gm_user_id = fields.Many2one(
        "res.users",
        related="company_id.acme_gm_user_id",
        string="General Manager",
        readonly=False,
        help="Approves Tier 3 / high-value Purchase Orders.",
    )
    acme_dgm_min_amount = fields.Monetary(
        related="company_id.acme_dgm_min_amount",
        currency_field="currency_id",
        string="DGM Minimum Approval Amount",
        readonly=False,
    )
    acme_dgm_max_amount = fields.Monetary(
        related="company_id.acme_dgm_max_amount",
        currency_field="currency_id",
        string="DGM Maximum Approval Amount (GM Threshold)",
        readonly=False,
    )
