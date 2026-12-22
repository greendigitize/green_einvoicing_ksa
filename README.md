<div align="center">

# Green E-Invoicing KSA

**Free, open-source ZATCA e-invoicing (Fatoora) for ERPNext**

Phase 1 (Generation) and Phase 2 (Integration) · ERPNext v15 and v16 · MIT License

</div>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-green.svg">
  <img alt="ERPNext" src="https://img.shields.io/badge/ERPNext-v15%20%7C%20v16-0089FF?logo=erpnext&logoColor=white">
  <img alt="Frappe" src="https://img.shields.io/badge/Frappe-Framework-black">
  <img alt="ZATCA" src="https://img.shields.io/badge/ZATCA-Phase%201%20%2B%202-1f8a4c">
  <img alt="Saudi Arabia" src="https://img.shields.io/badge/Made%20for-Saudi%20Arabia-006C35">
  <img alt="Free" src="https://img.shields.io/badge/Price-Free%20Forever-brightgreen">
  <img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-blue.svg">
</p>

<p align="center">
  <img src="./assets/01-company.png" width="85%" alt="Green E-Invoicing KSA">
</p>

<p align="center">
  <a href="https://raw.githubusercontent.com/greendigitize/green_einvoicing_ksa/main/assets/01-company.png"><img src="./assets/01-company.png" width="125" alt="Company tab" title="Company tab"></a> 
  <a href="https://raw.githubusercontent.com/greendigitize/green_einvoicing_ksa/main/assets/02-invoice-list.png"><img src="./assets/02-invoice-list.png" width="125" alt="Invoice list" title="Invoice list"></a> 
  <a href="https://raw.githubusercontent.com/greendigitize/green_einvoicing_ksa/main/assets/03-invoice.png"><img src="./assets/03-invoice.png" width="125" alt="Invoice with QR" title="Invoice with QR"></a> 
  <a href="https://raw.githubusercontent.com/greendigitize/green_einvoicing_ksa/main/assets/04-report.png"><img src="./assets/04-report.png" width="125" alt="Report" title="Report"></a> 
  <a href="https://raw.githubusercontent.com/greendigitize/green_einvoicing_ksa/main/assets/05-zatca-status.png"><img src="./assets/05-zatca-status.png" width="125" alt="ZATCA Status" title="ZATCA Status"></a> 
  <a href="https://raw.githubusercontent.com/greendigitize/green_einvoicing_ksa/main/assets/06-vat-summary.png"><img src="./assets/06-vat-summary.png" width="125" alt="VAT Summary" title="VAT Summary"></a>
</p>

<p align="center"><sub>Click a thumbnail to open that screenshot full size (image only).</sub></p>

---

## Overview

Green E-Invoicing KSA adds Saudi ZATCA e-invoicing to ERPNext without changing the way you already work. It uses the native Sales Invoice and POS Invoice, adds a **Green ZATCA Compliance** tab to the Company, and takes care of QR codes, XML, signing and reporting to ZATCA.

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

**Print formats**
- Bilingual (English / Arabic) A4 tax invoice with a large, crisp QR code.
- 80 mm thermal receipt for POS.
- Saudi Riyal symbol ⃁ and Arabic fonts included, nothing to install.

**Green Journal Voucher**
- Search any voucher (from the native form, an import or the Green page) by date, account, party, text or amount, and view it in a simple Account | Description | Debit | Credit layout.
- Print, PDF and Excel export, one voucher or the whole search, with your Letter Head and the name of the user who issued it.

**Ready for Saudi businesses**
- Saudi VAT 15% tax templates and the SAR currency are prepared automatically.
- Reports: **Green VAT Summary** and **Green ZATCA Status**, and the **Green Journal Voucher** page, all in the Accounting workspace card **Green ZATCA Master**.
- Status and errors shown on every invoice.
- The **UOM** column is shown in the items table of Sales, Purchase and POS invoices and stays there for every user (even after a hard refresh).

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

## PDF and Multi-Site Note (Test Servers)

PDFs are generated on the server, which has to be able to open its own site name. This works automatically with a real domain or when you open the site by its IP address. If you use made-up site names (for example `frappe.com` or `company.local`) that exist only in the hosts file of your **Windows computer**, or you run several sites on one bench (multitenancy), the server itself does not know those names and a PDF fails with `HostNotFoundError`.

Fix: on the **server**, map every site name to `127.0.0.1`, one line per site.

**Linux server (Ubuntu / Debian)**

```bash
echo "127.0.0.1 your-site-name" | sudo tee -a /etc/hosts
```

Repeat for each site, for example:

```bash
echo "127.0.0.1 company1.local" | sudo tee -a /etc/hosts
echo "127.0.0.1 company2.local" | sudo tee -a /etc/hosts
```

**Windows computer (only for opening the site in your browser)**

Open Notepad as Administrator, open `C:\Windows\System32\drivers\etc\hosts` and add one line per site with the **server's IP address**, then save:

```
192.168.8.68  your-site-name
192.168.8.68  company1.local
```

On Windows the line points to the server's IP. On the Linux server itself it points to `127.0.0.1`. If you open the site directly by IP address (for example `http://192.168.8.68`) no hosts entry is needed in the browser, but the server still needs the `127.0.0.1` line if the site name is not a real domain.

The app's own fonts are loaded from the app folder, so this is only needed for things outside the app, such as a Letter Head logo.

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
