# -*- coding: utf-8 -*-
{
    'name': 'ACME Purchase Enhancements',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Purchase',
    'summary': 'Custom procurement fields: Lead Time on lines, Reason and Tag on Purchase Orders',
    'description': """
ACME Procurement Enhancements:
==============================
- Adds **Lead Time** column between Unit Price and Taxes on Purchase Order lines.
- Adds **Reason** and **Tag** fields directly below Deliver To on the Purchase Order form.
- Tag management for purchase classification.
    """,
    'author': 'ACME / Toptech',
    'license': 'LGPL-3',
    'depends': [
        'purchase',
        'purchase_stock',
        'purchase_requisition',
        'approvals',
        'hr',
        'account',
        'stock',
        'project',
    ],
    'data': [
        'security/ir.model.access.csv',
        'data/purchase_approval_data.xml',
        'views/purchase_approval_limit_views.xml',
        'views/hr_job_views.xml',
        'views/purchase_order_views.xml',
        'views/purchase_requisition_views.xml',
        'views/purchase_request_views.xml',
        'views/res_config_settings_views.xml',
        'views/purchase_menu.xml',
    ],
    'pre_init_hook': 'pre_init_hook',
    'installable': True,
    'application': False,
    'auto_install': False,
}
