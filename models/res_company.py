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
