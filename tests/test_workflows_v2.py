"""End-to-end checks for approvals, one-click invoicing, quick jobs, sales,
purchase orders and the access-control matrix (runs the real Flask app on SQLite)."""
import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OWNER = ("admin@friedenproxy.com", "ChangeMe-Frieden-2026")
STAFF_PW = "StaffPassw0rd-long-1"


@pytest.fixture()
def crm(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SECRET_KEY", "x" * 40)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.syspath_prepend(str(ROOT))
    for name in ("app", "permissions", "operations", "relationship_engine", "documents_pdf"):
        sys.modules.pop(name, None)
    module = importlib.import_module("app")
    module.app.config["WTF_CSRF_ENABLED"] = False
    with module.app.app_context():
        for u in module.User.query.all():
            u.must_change_password = False
        module.db.session.commit()
    yield module
    sys.modules.pop("app", None)


def signed_in(crm, email, password):
    client = crm.app.test_client()
    assert client.post("/login", data={"email": email, "password": password}).status_code == 302
    return client


def add_user(crm, role, email):
    with crm.app.app_context():
        user = crm.User(full_name=role.title(), email=email, role=role, active=True)
        user.set_password(STAFF_PW)
        crm.db.session.add(user)
        crm.db.session.commit()
        return user.id


def make_accepted_quote(crm, owner):
    with crm.app.app_context():
        client = crm.Client(company_name="Hellmann Mas", contact_name="Mr Atapattu", address="Colombo")
        crm.db.session.add(client)
        crm.db.session.commit()
        client_id = client.id
    r = owner.post("/quotations/new", data={
        "client_id": client_id, "project_name": "CCTV install", "currency": "LKR",
        "item_description[]": ["IP camera", "NVR"], "item_quantity[]": ["4", "1"], "item_unit_price[]": ["25000", "80000"],
        "item_discount_type[]": ["percent", "fixed"], "item_discount_value[]": ["0", "5000"],
    })
    assert r.status_code == 302
    with crm.app.app_context():
        quote_id = crm.Quotation.query.one().id
    assert owner.post(f"/quotations/{quote_id}/submit").status_code == 302
    return quote_id


def test_quotation_flow_with_owner_self_approval_and_one_click_invoice(crm):
    owner = signed_in(crm, *OWNER)
    quote_id = make_accepted_quote(crm, owner)
    # Appears in the Pending approvals tab, and the nav shows it
    page = owner.get("/approvals").get_data(as_text=True)
    assert "CCTV install" in page and "Approve" in page
    # The owner prepared it AND can approve it (previously blocked)
    assert owner.post(f"/quotations/{quote_id}/approve", data={"next": "/approvals"}).status_code == 302
    assert owner.post(f"/quotations/{quote_id}/mark-sent", data={}).status_code == 302
    assert owner.post(f"/quotations/{quote_id}/status", data={"status": "Accepted"}).status_code == 302
    with crm.app.app_context():
        assert crm.db.session.get(crm.Quotation, quote_id).status == "Accepted"
    r = owner.post(f"/quotations/{quote_id}/create-invoice")
    assert r.status_code == 302
    with crm.app.app_context():
        invoice = crm.Invoice.query.one()
        assert invoice.status == "Issued"
        assert float(invoice.subtotal) == 180000.0 and float(invoice.discount_amount) == 5000.0
        assert float(invoice.balance_due) == 175000.0
        invoice_id = invoice.id
    # A second click does not create a duplicate
    owner.post(f"/quotations/{quote_id}/create-invoice")
    with crm.app.app_context():
        assert crm.Invoice.query.count() == 1
    for url in (f"/invoices/{invoice_id}/pdf", f"/quotations/{quote_id}/pdf"):
        r = owner.get(url)
        assert r.status_code == 200 and r.data.startswith(b"%PDF")


def test_non_owner_cannot_approve_own_quotation_but_owner_can_approve_for_them(crm):
    add_user(crm, "management", "mgr@example.com")
    mgr = signed_in(crm, "mgr@example.com", STAFF_PW)
    with crm.app.app_context():
        client = crm.Client(company_name="Acme")
        crm.db.session.add(client)
        crm.db.session.commit()
        cid = client.id
    mgr.post("/quotations/new", data={"client_id": cid, "project_name": "Wiring", "currency": "LKR",
                                      "item_description[]": ["Cable"], "item_quantity[]": ["1"], "item_unit_price[]": ["100"],
                                      "item_discount_type[]": ["percent"], "item_discount_value[]": ["0"]})
    with crm.app.app_context():
        qid = crm.Quotation.query.one().id
    mgr.post(f"/quotations/{qid}/submit")
    mgr.post(f"/quotations/{qid}/approve")
    with crm.app.app_context():
        assert crm.db.session.get(crm.Quotation, qid).status == "Pending Approval"
    owner = signed_in(crm, *OWNER)
    owner.post(f"/quotations/{qid}/approve")
    with crm.app.app_context():
        assert crm.db.session.get(crm.Quotation, qid).status == "Approved"


def test_return_to_draft(crm):
    owner = signed_in(crm, *OWNER)
    qid = make_accepted_quote(crm, owner)
    owner.post(f"/quotations/{qid}/return-to-draft", data={"note": "fix prices"})
    with crm.app.app_context():
        assert crm.db.session.get(crm.Quotation, qid).status == "Draft"


def test_purchase_order_with_new_supplier_and_new_items(crm):
    owner = signed_in(crm, *OWNER)
    r = owner.post("/purchase-orders", data={
        "supplier_id": "", "new_supplier_name": "Cable House", "currency": "LKR",
        "item_id": ["", ""], "new_item_name": ["CAT6 cable", ""], "new_item_unit": ["m", ""],
        "quantity": ["300", ""], "unit_cost": ["85", ""],
    }, follow_redirects=True)
    assert r.status_code == 200 and "created" in r.get_data(as_text=True)
    with crm.app.app_context():
        order = crm.PurchaseOrder.query.one()
        assert order.supplier.name == "Cable House" and float(order.total_value) == 25500.0
        order_id = order.id
    assert owner.get(f"/purchase-orders/{order_id}/pdf").data.startswith(b"%PDF")
    # an item row with quantity 0 gives a clear message and keeps the form
    r = owner.post("/purchase-orders", data={"supplier_id": "", "new_supplier_name": "Cable House", "currency": "LKR",
                                             "item_id": [""], "new_item_name": ["Plugs"], "new_item_unit": ["pcs"],
                                             "quantity": ["0"], "unit_cost": ["5"]})
    text = r.get_data(as_text=True)
    assert r.status_code == 200 and "Plugs" in text and "must be a finite positive" in text
    with crm.app.app_context():
        assert crm.PurchaseOrder.query.count() == 1 and crm.InventoryItem.query.filter_by(name="Plugs").count() == 0


def test_quick_job_charges_payments_profit_and_sales(crm):
    owner = signed_in(crm, *OWNER)
    r = owner.post("/quick-jobs/new", data={"customer_name": "Nimal", "item_description": "8ch DVR",
                                            "initial_charge_amount": "12000", "initial_charge_description": "Repair",
                                            "advance_amount": "2000", "advance_method": "Cash"})
    assert r.status_code == 302
    with crm.app.app_context():
        job = crm.QuickJob.query.one()
        job_id = job.id
        assert float(job.charged) == 12000 and float(job.paid) == 2000
    owner.post(f"/quick-jobs/{job_id}/entries", data={"entry_type": "Charge", "description": "Power supply", "amount": "3000"})
    owner.post(f"/quick-jobs/{job_id}/entries", data={"entry_type": "Cost", "description": "PSU part", "amount": "1800"})
    owner.post(f"/quick-jobs/{job_id}/entries", data={"entry_type": "Payment", "amount": "99999", "method": "Cash"})  # too much
    owner.post(f"/quick-jobs/{job_id}/entries", data={"entry_type": "Payment", "amount": "13000", "method": "Cash"})
    with crm.app.app_context():
        job = crm.db.session.get(crm.QuickJob, job_id)
        assert float(job.charged) == 15000 and float(job.cost) == 1800 and float(job.paid) == 15000
        assert float(job.profit) == 13200 and job.payment_state == "Paid"
    sales = owner.get("/sales?period=today").get_data(as_text=True)
    assert "13,200.00" in sales and "15,000.00" in sales
    assert owner.get(f"/quick-jobs/{job_id}/bill.pdf").data.startswith(b"%PDF")
    assert owner.get("/quick-jobs").status_code == 200


def test_access_control_matrix_grants_and_removes(crm):
    tech_id = add_user(crm, "technical", "tech@example.com")
    mgr_id = add_user(crm, "management", "mgr@example.com")
    tech = signed_in(crm, "tech@example.com", STAFF_PW)
    assert tech.get("/quick-jobs").status_code == 403
    assert tech.get("/approvals").status_code == 403
    owner = signed_in(crm, *OWNER)
    owner.post("/team/permissions", data={"user_id": tech_id, "permissions": ["quickjobs.view", "quickjobs.manage"]})
    assert tech.get("/quick-jobs").status_code == 200
    # still no profit view or payments
    assert tech.get("/sales").status_code == 403
    # the owner can switch a management default OFF for one person
    mgr = signed_in(crm, "mgr@example.com", STAFF_PW)
    assert mgr.get("/payments").status_code == 200
    owner.post("/team/permissions", data={"user_id": mgr_id, "permissions": ["clients.view", "quotations.view"]})
    assert mgr.get("/payments").status_code == 403
    assert mgr.get("/invoices").status_code == 403
    # and reset restores role defaults
    owner.post("/team/permissions", data={"user_id": mgr_id, "reset": "1"})
    assert mgr.get("/payments").status_code == 200


def test_management_cannot_delegate_owner_only_permissions(crm):
    add_user(crm, "management", "mgr@example.com")
    worker_id = add_user(crm, "worker", "w@example.com")
    mgr = signed_in(crm, "mgr@example.com", STAFF_PW)
    r = mgr.post("/team/permissions", data={"user_id": worker_id, "permissions": ["quotations.approve"]})
    assert r.status_code == 403


def test_existing_database_without_new_column_is_upgraded(crm, tmp_path, monkeypatch):
    from sqlalchemy import inspect, text
    with crm.app.app_context():
        with crm.db.engine.begin() as conn:
            conn.execute(text('ALTER TABLE "user" DROP COLUMN denied_permissions'))
        assert "denied_permissions" not in {c["name"] for c in inspect(crm.db.engine).get_columns("user")}
    sys.modules.pop("app", None)
    again = importlib.import_module("app")
    with again.app.app_context():
        assert "denied_permissions" in {c["name"] for c in inspect(again.db.engine).get_columns("user")}


def test_accept_and_invoice_in_one_step_from_approved_quotation(crm):
    owner = signed_in(crm, *OWNER)
    quote_id = make_accepted_quote(crm, owner)
    assert owner.post(f"/quotations/{quote_id}/approve").status_code == 302
    page = owner.get(f"/quotations/{quote_id}").get_data(as_text=True)
    assert "Accept &amp; create invoice" in page
    r = owner.post(f"/quotations/{quote_id}/accept-and-invoice")
    assert r.status_code == 302 and "/invoices/" in r.headers["Location"]
    with crm.app.app_context():
        assert crm.db.session.get(crm.Quotation, quote_id).status == "Accepted"
        assert crm.Invoice.query.count() == 1
        assert crm.Project.query.filter_by(quotation_id=quote_id).count() == 1
    # clicking again does not duplicate anything
    owner.post(f"/quotations/{quote_id}/accept-and-invoice")
    with crm.app.app_context():
        assert crm.Invoice.query.count() == 1
