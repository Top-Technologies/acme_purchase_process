# -*- coding: utf-8 -*-
from odoo import fields, models


class HrJob(models.Model):
    _inherit = "hr.job"

    is_gm = fields.Boolean(
        string="GM",
        default=False,
        help="Check if this job position is General Manager (GM) for purchase approval notifications.",
    )
    is_dgm = fields.Boolean(
        string="DGM",
        default=False,
        help="Check if this job position is Deputy General Manager (DGM) for purchase approval notifications.",
    )
