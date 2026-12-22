<div align="center">

# Green E-Invoicing KSA

**Free, open-source ZATCA e-invoicing (Fatoora) for ERPNext**

Phase 1 (Generation) and Phase 2 (Integration) · ERPNext v15 and v16 · MIT License

</div>

---

## Overview

Green E-Invoicing KSA adds Saudi ZATCA e-invoicing to ERPNext without changing the way you already work. It uses the native Sales Invoice and POS Invoice, adds a **Green Compliance** tab to the Company, and takes care of QR codes, XML, signing and reporting to ZATCA.

## Features

**ZATCA compliance**
- Phase 1: ZATCA QR code on every invoice.
- Phase 2: UBL 2.1 XML, hash chain, XAdES digital signature and the full Phase 2 QR code.
- Clearance of Standard (B2B) invoices and reporting of Simplified (B2C) invoices.
- Credit Notes (Sales Returns) and Debit Notes, linked to the original invoice.
- Sales Invoice and POS Invoice supported, including POS returns.

**Easy onboarding**
- Guided onboarding from the Company form: pick the environment (Sandbox, Simulation, Production), enter the OTP from the Fatoora portal, and the app does the rest.
- Private key, tokens and secrets are stored in encrypted Password fields. Only a System Manager can onboard or reset.

**Smart invoicing**
- The Customer Type decides the invoice: Company / Partnership = Standard (B2B), Individual = Simplified (B2C).
- Company setting **Invoice Submission (Phase 2)**: *Auto* sends on submit, *Manual* lets you send later, one invoice or in bulk, with **Send to ZATCA**.
- Accepted invoices are never sent twice. Failed invoices can be sent again.
- The app never switches to Production by itself.

**Protection of issued invoices**
- After submit, customer, dates, items, prices, quantities and taxes are locked. Corrections are made with a Credit Note or Debit Note, as ZATCA requires.
- Company and customer details (name, VAT, CR, address) are saved at issue time, and a re-print always shows the invoice as it was issued.
- Salesperson and warehouse / store can still be changed from the **ZATCA** menu, because ZATCA does not use them.

**Print formats**
- Bilingual (English / Arabic) A4 tax invoice with a large, crisp QR code.
- 80 mm thermal receipt for POS.
- Saudi Riyal symbol ⃁ and Arabic fonts included, nothing to install.

**Green Journal Voucher**
- Search any voucher (from the native form, an import or the Green page) by date, account, party, text or amount, and view it in a simple Account | Description | Debit | Credit layout.
- Print, PDF and Excel export, one voucher or the whole search.

**Ready for Saudi businesses**
- Saudi VAT 15% tax templates and the SAR currency are prepared automatically.
- Reports: **Green VAT Summary** and **Green ZATCA Status**.
- Status and errors shown on every invoice.

## Benefits

- **Free forever**: open source under the MIT license, no subscription.
- **Native**: works inside standard ERPNext screens and flow.
- **Safe**: sensitive keys are encrypted, issued invoices cannot be altered.
- **Simple**: connect once, then invoices are handled automatically or in a click.
- **Maintained for current versions**: ERPNext v15 and v16.

## Requirements

- ERPNext v15 or v16
- A ZATCA-registered VAT number and a Fatoora portal account (for Phase 2)

## Installation

```bash
cd ~/frappe-bench
bench get-app https://github.com/greendigitize/green_einvoicing_ksa.git
bench --site your-site-name install-app green_einvoicing_ksa
bench --site your-site-name migrate
bench restart
```

## Getting Started

1. Open **Company** and go to the **Green ZATCA Compliance** tab.
2. Fill in the Saudi VAT number, commercial registration and address.
3. Choose **Phase 1** (QR only) or **Phase 2** (integration with ZATCA).
4. For Phase 2, choose the environment and enter the OTP generated in the Fatoora portal. Use **Sandbox** first to try the app safely (OTP `123345`).
5. Create and submit Sales Invoices as usual.

> Always test in Sandbox or Simulation before using Production, and keep your own VAT advisor in the loop. The software is provided as is, without warranty.

## Note for Test Servers and Multi-Site Benches

PDFs are generated on the server, so the server must be able to reach its own site name. This is automatic on a normal domain or IP. If you test with a made-up site name (for example `frappe.com`) or run several sites on one bench (multitenancy), and a PDF fails with `HostNotFoundError`, add each site name to the server's hosts file:

```
echo "127.0.0.1 your-site-name" | sudo tee -a /etc/hosts
```

Use one line per site. The app's own fonts are loaded from the app folder, so this is only needed for resources outside the app (for example a Letter Head logo).

## Support and Contact

**Green Digitize**
Email: [greendigitize@gmail.com](mailto:greendigitize@gmail.com)
GitHub: [github.com/greendigitize](https://github.com/greendigitize)

Issues and suggestions are welcome on the GitHub Issues page.

## License

MIT, see [license.txt](license.txt).

---

<div align="center">

**greendigitize@gmail.com by HAFIZ SAQIB**

Made with 💝 from Pakistan

</div>
