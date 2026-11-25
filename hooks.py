# -*- coding: utf-8 -*-

def pre_init_hook(env):
    """Add missing columns to `res_company` if they do not exist.
    In Odoo 19, pre_init_hook receives `env` instead of `cr`.
    """
    cr = getattr(env, "cr", env)
    # Check column existence
    cr.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name='res_company' AND column_name='acme_dgm_user_id'"
    )
    if not cr.fetchone():
        cr.execute(
            "ALTER TABLE res_company ADD COLUMN IF NOT EXISTS acme_dgm_user_id integer"
        )
    cr.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name='res_company' AND column_name='acme_gm_user_id'"
    )
    if not cr.fetchone():
        cr.execute(
            "ALTER TABLE res_company ADD COLUMN IF NOT EXISTS acme_gm_user_id integer"
        )
