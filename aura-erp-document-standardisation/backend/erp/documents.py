"""Builds each business document (PDF + email/WhatsApp details) and sends it."""
import re
from datetime import timedelta
from decimal import Decimal
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.mail import EmailMessage
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import money
from .pdf import build_pdf, build_po_pdf, build_tax_invoice_pdf


def tax_lines(tax, party_state):
    """Intra-state => CGST+SGST halves; inter-state => IGST."""
    if (party_state or "").strip().lower() == settings.COMPANY_STATE.lower():
        half = money(tax / 2)
        return [("CGST", half), ("SGST", tax - half)]
    return [("IGST", tax)]


def party(o):
    return [o.name, o.contact_person, o.address, ", ".join(x for x in [getattr(o, "city", ""), o.state] if x),
            f"GSTIN: {o.gstin}" if o.gstin else "", f"Ph: {o.phone}" if o.phone else ""]


def _items(qs):
    return [dict(desc=i.description, hsn=i.hsn_sac, qty=i.qty, rate=i.rate,
                 disc=getattr(i, "discount_percent", 0), gst=i.gst_percent, amount=i.taxable) for i in qs]


def _safe(name):
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", name)


SALUTATION_BODY = {
    "quotation": "As per our discussion, please find below our quotation for {subject} for your kind perusal.",
    "proforma": "As per our discussion, please find below our proforma invoice for {subject} for your kind perusal.",
    "po": "As per our discussion, please find below the Purchase Order for {subject} for your necessary action and confirmation.",
    "invoice": "As per our discussion, please find below the Tax Invoice for {subject} for your reference and payment processing.",
    "receipt": "Thank you for your payment. Please find below the receipt for {subject} for your records.",
}


def salutation(kind, party_obj, subject):
    """Opening salutation used by EVERY outgoing document (quotation, PO, tax invoice, proforma, receipt):
         Kind attention: Mr./Ms. <contact person>
         As per our discussion, please find below ... <subject> ... for your ...
    The optional 'title' on the customer/distributor replaces the generic 'Mr./Ms.'."""
    person = (getattr(party_obj, "contact_person", "") or party_obj.name).strip()
    honorific = (getattr(party_obj, "title", "") or "Mr./Ms.").strip()
    return (f"Kind attention: {honorific} {person}",
            SALUTATION_BODY[kind].format(subject=(subject or "the proposed requirement").strip()))


def quotation_doc(q):
    r = q.latest_revision
    # Use product master names where available; fall back to the line description for custom items.
    product_names = []
    for line in r.items.select_related("product").all():
        name = (line.product.name if line.product_id and line.product else line.description) or "PRODUCT"
        if name not in product_names:
            product_names.append(name.strip())
    heading_products = " + ".join(product_names) or (r.subject or "PRODUCT")
    proposal_heading = f"PROPOSAL FOR {heading_products} REVISION R{r.rev_no}".upper()
    terms = (r.terms or "").strip()
    # Replace the old one-line default, but preserve user-entered/custom terms.
    if not terms or terms == "Payment: 100% advance. Prices are exclusive of GST unless stated.":
        terms = settings.QUOTATION_STANDARD_TERMS
    totals = [("Sub Total", r.subtotal)] + tax_lines(r.tax_total, q.customer.state) + [("Total", r.grand_total)]
    pdf = build_pdf(proposal_heading,
        [("Quotation No", q.number), ("Revision", f"R{r.rev_no}"), ("Date", r.created_at.strftime("%d-%m-%Y")),
         ("Valid till", (r.created_at + timedelta(days=15)).strftime("%d-%m-%Y")), ("Sales person", q.owner.get_full_name() or q.owner.username)],
        "Quote To", party(q.customer), _items(r.items.all()), totals,
        [("Terms & Conditions", terms), ("Notes", r.notes)],
        salutation=salutation("quotation", q.customer, r.subject), title_size=13)
    return dict(filename=_safe(f"{q.number}-R{r.rev_no}") + ".pdf", pdf=pdf, email=q.customer.email, phone=q.customer.phone,
                subject=f"Quotation {q.number} (R{r.rev_no}) from {settings.COMPANY_NAME}",
                body=f"Dear {q.customer.contact_person or q.customer.name},\n\nGreetings from {settings.COMPANY_NAME}. As discussed, please find quotation {q.number} (R{r.rev_no}) attached for your review. Kindly let us know if you need any clarification.\n\nWarm regards,\n{settings.COMPANY_NAME}")


def proforma_doc(p):
    q, r = p.quotation, p.revision
    totals = [("Sub Total", r.subtotal)] + tax_lines(r.tax_total, q.customer.state) + [("Total", r.grand_total)]
    if p.paid:
        totals = totals[:-1] + [("Total", r.grand_total), ("Paid", p.paid), ("Balance Due", p.balance)]
    pdf = build_pdf("PROFORMA INVOICE",
        [("Proforma No", p.number), ("Date", p.issue_date.strftime("%d-%m-%Y")), ("Quotation Ref", f"{q.number}-R{r.rev_no}"),
         ("Customer PO No", q.po_number), ("Customer PO Date", q.po_date.strftime("%d-%m-%Y") if q.po_date else "")],
        "Bill To", party(q.customer), _items(r.items.all()), totals,
        [("Bank Details", settings.COMPANY_BANK.replace("|", "\n")), ("Terms & Conditions", r.terms)],
        salutation=salutation("proforma", q.customer, r.subject))
    return dict(filename=_safe(p.number) + ".pdf", pdf=pdf, email=q.customer.email, phone=q.customer.phone,
                subject=f"Proforma Invoice {p.number} from {settings.COMPANY_NAME}",
                body=f"Dear {q.customer.contact_person or q.customer.name},\n\nGreetings from {settings.COMPANY_NAME}. With reference to your PO {q.po_number}, please find proforma invoice {p.number} attached for your kind review. Please contact us if any clarification is required.\n\nWarm regards,\n{settings.COMPANY_NAME}")


def receipt_doc(rc):
    """Payment receipt. Works for receipts against a customer tax invoice (current flow)
    and against a proforma invoice (legacy flow, retained)."""
    inv = rc.tax_invoice
    if inv is not None:
        cust, ref, total, balance, subject = inv.customer, inv.number, inv.grand_total, inv.balance, inv.project or inv.number
        kind = "tax invoice"
    else:
        p = rc.proforma
        cust, ref, total, balance = p.quotation.customer, p.number, p.total, p.balance
        subject, kind = p.revision.subject or p.number, "proforma"
    pdf = build_pdf("PAYMENT RECEIPT",
        [("Receipt No", rc.number), ("Date", rc.received_on.strftime("%d-%m-%Y")), ("Mode", rc.mode),
         ("Reference", rc.reference), ("Against", ref)],
        "Received From", party(cust),
        [dict(desc=f"Payment against {kind} {ref}", qty=1, rate=rc.amount, gst=0, amount=rc.amount)],
        [("Amount Received", rc.amount), (f"{kind.title()} Total", total), ("Balance Due", balance)],
        [("Note", "Thank you for your payment.")],
        salutation=salutation("receipt", cust, subject))
    return dict(filename=_safe(rc.number) + ".pdf", pdf=pdf, email=cust.email, phone=cust.phone,
                subject=f"Payment receipt {rc.number} from {settings.COMPANY_NAME}",
                body=f"Dear {cust.contact_person or cust.name},\n\nGreetings from {settings.COMPANY_NAME}. We acknowledge receipt of Rs. {rc.amount}. Please find receipt {rc.number} attached for your records. Thank you for your payment.\n\nWarm regards,\n{settings.COMPANY_NAME}")


def tax_invoice_doc(inv):
    """Customer Tax Invoice: salutation first, then the invoice block, terms and signature."""
    c = inv.customer
    intra = (c.state or "").strip().lower() == settings.COMPANY_STATE.lower()
    items = []
    for i in inv.items.all():
        items.append(dict(desc=i.description, hsn=i.hsn_sac, qty=i.qty, gst=i.gst_percent, amount=i.taxable,
                          rate=money(i.taxable / i.qty) if i.qty else i.rate))      # effective (post-discount) rate
    today = timezone.localdate()
    sched = []
    for inst, _paid, out in inv.installment_status():
        state = "Paid" if out <= 0 else ("Overdue" if inst.due_date < today else "Pending")
        sched.append((inst.label or f"Instalment {inst.seq}", inst.due_date.strftime("%d-%m-%Y"), inst.amount, state))
    o = inv.order
    custom_invoice_terms = (inv.terms or "").strip()
    invoice_terms = "\n\n".join(part for part in (
        f"Payment terms: {custom_invoice_terms}" if custom_invoice_terms else "",
        settings.TAX_INVOICE_STANDARD_TERMS,
    ) if part)
    pdf = build_tax_invoice_pdf(
        inv.number,
        [("Invoice Date", inv.invoice_date.strftime("%d/%m/%Y")), ("Due Date", inv.due_date.strftime("%d/%m/%Y")),
         ("Credit Days", str(inv.credit_days)), ("Customer PO", o.customer_po_number),
         ("Customer PO Date", o.customer_po_date.strftime("%d/%m/%Y") if o.customer_po_date else ""),
         ("Order Ref", o.number), ("Place of Supply", c.state)],
        party(c),
        [c.name, c.address, f"GSTIN: {c.gstin}" if c.gstin else ""],
        items, intra, salutation=salutation("invoice", c, inv.project),
        bank=settings.COMPANY_BANK.replace("|", "\n"), terms=invoice_terms,
        tds_declaration=settings.TAX_INVOICE_TDS_DECLARATION, installments=sched,
        cancelled=inv.status == "CANCELLED")
    return dict(filename=_safe(inv.number) + ".pdf", pdf=pdf, email=c.email, phone=c.phone,
                subject=f"Tax Invoice {inv.number} from {settings.COMPANY_NAME}",
                body=f"Dear {c.contact_person or c.name},\n\nGreetings from {settings.COMPANY_NAME}. With reference to your PO {o.customer_po_number}, please find Tax Invoice {inv.number} for Rs. {inv.grand_total} attached for your reference and payment processing. Payment is due on {inv.due_date.strftime('%d-%m-%Y')}. Kindly contact us if any clarification is required.\n\nWarm regards,\n{settings.COMPANY_NAME}")


def po_doc(po):
    """Zoho-style purchase order (see pdf.build_po_pdf). Salutation first, then the PO block."""
    d = po.distributor
    intra = (d.state or "").strip().lower() == settings.COMPANY_STATE.lower()
    subject = po.reference or po.project or po.end_user or "the requested supplies"
    pdf = build_po_pdf(
        po.number,
        [("Order Date", po.order_date.strftime("%d/%m/%Y")),
         ("Expected Delivery", po.expected_delivery.strftime("%d/%m/%Y") if po.expected_delivery else ""),
         ("End-User Company", po.end_user), ("Project", po.project),
         ("Reference", po.reference), ("Status", po.get_status_display())],
        party(d),
        [settings.COMPANY_NAME] + settings.COMPANY_ADDRESS.split("\n") + [f"GSTIN: {settings.COMPANY_GSTIN}"],
        _items(po.items.all()), intra, notes=po.notes, terms=po.terms,
        salutation=salutation("po", d, subject))
    return dict(filename=_safe(po.number) + ".pdf", pdf=pdf, email=d.email, phone=d.phone,
                subject=f"Purchase Order {po.number} from {settings.COMPANY_NAME}",
                body=f"Dear {d.contact_person or d.name},\n\nGreetings from {settings.COMPANY_NAME}. Please find purchase order {po.number} attached, issued with reference to {po.reference or 'our discussion'}. Kindly acknowledge receipt and confirm the expected delivery schedule.\n\nWarm regards,\n{settings.COMPANY_NAME}")


def _phone(raw):
    digits = re.sub(r"\D", "", raw or "")
    return "91" + digits if len(digits) == 10 else digits


def send_email(d):
    m = EmailMessage(d["subject"], d["body"], to=[d["email"]])
    m.attach(d["filename"], d["pdf"], "application/pdf")
    m.send(fail_silently=False)


def send_whatsapp(d):
    """Returns (sent, link). Uses Meta WhatsApp Cloud API if configured, else a click-to-chat link.
    NOTE: Meta only allows free-form documents within 24h of the customer's last message;
    otherwise you need an approved template (ask me to add it once you have one)."""
    phone = _phone(d["phone"])
    link = f"https://wa.me/{phone}?text={quote(d['body'])}" if phone else ""
    if not (settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_ID and phone):
        return False, link
    base = f"https://graph.facebook.com/v20.0/{settings.WHATSAPP_PHONE_ID}"
    h = {"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}"}
    up = requests.post(base + "/media", headers=h, data={"messaging_product": "whatsapp", "type": "application/pdf"},
                       files={"file": (d["filename"], d["pdf"], "application/pdf")}, timeout=30)
    up.raise_for_status()
    msg = requests.post(base + "/messages", headers=h, timeout=30, json={
        "messaging_product": "whatsapp", "to": phone, "type": "document",
        "document": {"id": up.json()["id"], "filename": d["filename"], "caption": d["body"][:900]}})
    msg.raise_for_status()
    return True, link


class DocMixin:
    """Adds GET <id>/pdf/ and POST <id>/send/ to any viewset. Set doc_builder = staticmethod(fn)."""
    doc_builder = None

    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        d = self.doc_builder(self.get_object())
        resp = HttpResponse(d["pdf"], content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{d["filename"]}"'
        return resp

    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        obj = self.get_object(); d = self.doc_builder(obj)
        channels = request.data.get("channels", ["email", "whatsapp"])
        msgs, wa_sent, link = [], False, ""
        if "email" in channels:
            if not d["email"]:
                msgs.append("No email address on record")
            else:
                try:
                    send_email(d); msgs.append(f"Email sent to {d['email']}")
                    if hasattr(obj, "emailed_at"):
                        obj.emailed_at = timezone.now(); obj.save(update_fields=["emailed_at"])
                except Exception as e:
                    msgs.append(f"Email failed: {e}")
        if "whatsapp" in channels:
            try:
                wa_sent, link = send_whatsapp(d)
                msgs.append("WhatsApp sent" if wa_sent else "WhatsApp not configured / no phone: use the chat link")
                if wa_sent and hasattr(obj, "whatsapp_at"):
                    obj.whatsapp_at = timezone.now(); obj.save(update_fields=["whatsapp_at"])
            except Exception as e:
                msgs.append(f"WhatsApp failed: {e}")
        return Response({"message": " | ".join(msgs), "whatsapp_sent": wa_sent, "whatsapp_link": link})
