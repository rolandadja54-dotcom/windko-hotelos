"""Plans, features and limits"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

FEATURES = {
    "basic": """whatsapp_assistant guest_faq room_information booking_enquiries manual_payment_verification
        reservation_tickets room_status manual_housekeeping_notifications complaints staff_notifications basic_reports""",
    "standard": """voice_receptionist live_availability reservation_automation payment_gateway
        automated_payment_verification housekeeping_automation complaint_automation guest_retention
        advanced_revenue_reports inventory_management expense_management""",
    "premium": """multi_property_management department_voice_routing call_analytics pms_integrations channel_sync
        group_reservations corporate_accounts advanced_staff_management approval_workflows maintenance_management
        vip_guests guest_crm management_analytics revenue_forecasting property_comparisons advanced_inventory
        purchase_approvals supplier_management department_budgets""",
}
CODES = ["properties", "staff_accounts", "monthly_reservations", "ai_conversations", "ai_voice_minutes", "integrations"]
LIMITS = {"basic": [1, 5, 300, 500, 0, 1], "standard": [1, 20, 2000, 3000, 500, 3],
          "premium": [10, 100, 20000, 20000, 3000, 10]}
ORDER = ["basic", "standard", "premium"]


def upgrade():
    for code in ORDER:
        op.execute(f"INSERT INTO plans (code, name) VALUES ('{code}', '{code.title()}')")
    for level, plan in enumerate(ORDER):
        for feature in FEATURES[plan].split():
            op.execute(f"INSERT INTO features (code) VALUES ('{feature}')")
            for included in ORDER[level:]:
                op.execute(f"""INSERT INTO plan_features (plan_id, feature_id)
                    SELECT p.id, f.id FROM plans p, features f WHERE p.code = '{included}' AND f.code = '{feature}'""")
    for plan, values in LIMITS.items():
        for code, value in zip(CODES, values):
            op.execute(f"""INSERT INTO plan_limits (plan_id, code, maximum)
                SELECT id, '{code}', {value} FROM plans WHERE code = '{plan}'""")
    op.execute("""INSERT INTO subscriptions (organization_id, plan_id, status, ends_at)
        SELECT o.id, p.id, 'trial', now() + interval '14 days' FROM organizations o, plans p
        WHERE p.code = 'basic' AND NOT EXISTS (SELECT 1 FROM subscriptions s WHERE s.organization_id = o.id)""")


def downgrade():
    for table in ["subscriptions", "plan_limits", "plan_features", "features", "plans"]:
        op.execute(f"DELETE FROM {table}")
