# 25-minute rehearsal for the senior presentation
Use a **test copy** (run `SEED_DEMO_DATA.bat` on a scratch folder, never on live data). Log in as each role.

1. **Sales**: Quotations → mark one WON → Order Approvals → *New* from that quotation (customer PO no.) → *Submit to Purchase*.
2. **Purchase**: *Purchase Verification* tab → open → pick distributor + cost per line → *Verify & send to Accounts*.
   ✔ No PO exists yet; order left Purchase's verify tab.
3. **Accounts**: *Pending Accounts* → open → *Approve*. (Try *Put on hold* once, then release.)
4. **Purchase**: *POs to Raise* → enter a **part** quantity → *Raise PO(s)* → open again, raise the **rest**, optionally from another distributor.
   ✔ Two POs on one OAF; order moves to *PO(s) Raised* when nothing is left.
5. **Purchase**: Distributor Invoices → receive part of PO 1 (stock goes up). ✔ Stock page.
6. **Accounts › Pending / Completed Invoices**: order is under *Pending* (expand). Create a tax invoice for the received qty
   (stock goes down). Receive the rest, invoice the rest → order moves to *Completed*. Try the Month / Year filters.
7. **Accounts › Tax Invoices** → *Record payment* (partial) → send receipt. Balance shown.
8. **Accounts › ORC Master (PAN)**: add a recipient; try a bad PAN (rejected) and a duplicate PAN (rejected).
9. **Accounts › ORC**: *New ORC* → choose the case, recipient, tick a product, qty, % → *Save as draft* → *Submit*.
10. **Accounts**: try to approve → not possible. **Super Admin**: ORC → *Approve*. Check gross / TDS / net.
11. **Accounts › Cases**: the case is **red** ("OPEN · ORC UNPAID"); click *Why open?*.
12. **Accounts › ORC**: *Record payment* (partial) → still red → pay the balance. Pay the customer invoice fully too.
    ✔ Case turns **Closed** with a date.
13. **Accounts › Reports › ORC Reports**: Case-wise, Recipient-wise, Monthly, Quarterly, Yearly; *Export CSV*.
14. **Accounts Dashboard**: KPIs agree with the queue counts.
15. **Super Admin**: Stop an order → confirm invoicing and goods receipt are refused; Resume.
