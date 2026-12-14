# Daily Retail Pharmacy Sales and Stock Dataset from Indonesia (2023–2025)

This repository accompanies the Data in Brief article of the same title. It contains retrospective
sales-transaction and stock-movement records from a single privately-owned retail pharmacy in
Indonesia, covering 2 January 2023 – 31 December 2025, in both **Raw** and **Processed** form.

## Repository structure

```
.
├── README.md
├── raw_dataset/
│   ├── sales_raw.csv          (649,656 rows × 35 columns)
│   └── stock_raw.csv          (804,027 rows × 15 columns)
├── processed_dataset/
│   ├── sales_processed.csv    (627,389 rows × 35 columns)
│   ├── stock_processed.csv    (775,560 rows × 21 columns)
│   └── EDA Notebook/
│       ├── EDA_Analysis.ipynb
│       ├── 01_Sales_Temporal_Trends.png
│       ├── 02_Sales_Data_Composition.png
│       ├── 03_Stock_Movements.png
│       └── 04_Temporal_Patterns.png
└── processing script/
    ├── generate_raw.py
    └── generate_processed.py
```

`generate_raw.py` produces the Raw CSVs from the original Excel exports (header-row removal,
anonymization of personal names, supplier names and supplier invoice numbers, generalization of a few
location-revealing values, column-header translation to English). `generate_processed.py` produces the
Processed CSVs from the Raw CSVs (category filtering, datetime/quantity parsing, value cleaning).

## Reproducing the dataset

Requirements: Python 3 (developed and tested with Python 3.13) with `pandas` and `openpyxl`
(`pip install pandas openpyxl`).

Both scripts work with the folder layout shown above and can be started from any working
directory. `--root` is the dataset folder, i.e. the folder that contains `raw_dataset/`,
`processed_dataset/` and `processing script/`. If `--root` is left out, the parent folder of
`processing script/` is used, so for the layout above no option is needed at all.

**1. Processed dataset, from the published Raw CSVs** (no additional files needed):

```
python "processing script/generate_processed.py" --root "path/to/dataset"
```

This reads `raw_dataset/sales_raw.csv` and `raw_dataset/stock_raw.csv` and writes
`processed_dataset/sales_processed.csv` and `processed_dataset/stock_processed.csv`.

**2. Raw dataset, from the original Excel exports.** The original exports (`Sales 2023-2025.xlsx`
and `Stock 2023-2025.xlsx`) contain personal information and are therefore **not** part of this
dataset, so this step can only be reproduced by whoever holds them. Keep them **outside** the
dataset folder, together with the private value-replacement list `_PRIVATE_value_replacements.csv`
(see the PII section below), and point to each Excel file with its own option (`--sales` and
`--stock`, also accepted as `--sales-input` and `--stock-input`):

```
python "processing script/generate_raw.py" --root "path/to/dataset" --sales "path/to/Sales 2023-2025.xlsx" --stock "path/to/Stock 2023-2025.xlsx"
```

The script writes `raw_dataset/sales_raw.csv` and `raw_dataset/stock_raw.csv`. It reads the private
value-replacement list from the folder that holds the Stock Excel export (or from the folder given
with `--map-dir`) and stops if the list is missing, unless `--no-replacements` is given. It also
writes the private file `_PRIVATE_anonymization_map.csv` to that same folder, never inside the
dataset folder. Neither private file may be shared.

## Raw vs. Processed — what's different

Both versions now have **English column headers**. The difference between them is **not**
language, it's cleanliness:

- **Raw**: column headers translated, but *values* are exactly as exported from the POS system (apart
  from the anonymization of personal names, supplier names and supplier invoice numbers, and a few
  generalized location-revealing values; see the PII section) —
  free text, Indonesian-formatted numbers (comma decimal, dot thousands separator), combined
  fields not yet split, inconsistent spelling in free-text fields.
- **Processed**: values parsed, cleaned, and standardized — datetimes split into components,
  numeric fields converted to proper numeric types, free-text transaction descriptions
  normalized into a fixed set of categories, non-pharmaceutical product categories excluded.

Some columns keep the same name in both versions even though their values are cleaned in Processed:
e.g. `PriceTier` holds text like `"Harga Jual 1"` in Raw and the integer `1` in Processed, and the same
applies to the percentage columns and `IsMember` (see the tables below). Where a Raw field is split or
reshaped into other Processed columns, the Raw column has its own name (`DateTime`, `Shift`,
`BatchAndExpiryDate`, `TransactionDescription`) that is not reused in Processed.

## Column translation reference — Sales

**Indonesian → English (Raw column names)**

| Indonesian | English | | Indonesian | English |
|---|---|---|---|---|
| No | RowNumber | | No. Faktur Pajak | TaxInvoiceNumber |
| Tanggal | DateTime | | Subtotal | Subtotal |
| Shift | Shift | | Diskon Faktur | InvoiceDiscountPct |
| Kasir | CashierID | | Promo Member | IsMember |
| No. Faktur | InvoiceNumber | | Diskon Promo | PromoDiscountPct |
| Pabrik | Manufacturer | | Pajak Faktur | TaxAmount |
| Golongan | DrugClass | | Biaya | AdditionalFee |
| Kategori | Category | | Jenis | PaymentType |
| Kode Obat | DrugCode | | Jumlah Cetak | PrintCount |
| Nama Obat | DrugName | | Total | TotalPrice |
| No. Batch & ED | BatchAndExpiryDate | | No. Resep | PrescriptionNumber |
| Jumlah | Quantity | | Nama Pasien | PatientID |
| Satuan | Unit | | Nama Dokter | DoctorID |
| Harga Jual | PriceTier | | Sales | SalespersonID |
| Harga | UnitPrice | | Promo Penjualan | SalesPromo |
| Diskon | DiscountPct | | Nama Promo | PromoName |
| Nominal Diskon | DiscountAmount | | | |
| Tuslah | ServiceFee | | | |
| Embalase | PackagingFee | | | |

**Where Raw and Processed differ** (everything not listed here keeps the same name and same values)

| Raw column | Becomes in Processed |
|---|---|
| DateTime | Split into `Date`, `Year`, `Month`, `Day`, `DayOfWeek`, `Time`, `Hour` |
| Shift | Trimmed to `ShiftPeriod` (`PAGI` or `SORE`, upper-cased; the pharmacy has no night shift) |
| BatchAndExpiryDate | Split into `BatchNumber`, `ExpiryDate`. A line filled from several batches lists several `BATCH (ED : YYYY-MM-DD)` pairs in Raw; Processed keeps only the first pair (9,347 lines). |
| PriceTier | Text label (`"Harga Jual 1"`) → integer `1`/`2`/`3` |
| DiscountPct, InvoiceDiscountPct, PromoDiscountPct, TaxAmount | `"8%"` string → float `8.0` |
| IsMember | Member-type text → binary `0`/`1` (constant `0` here: see note below) |

**Constant columns kept as exported.** Four Sales columns hold a single value in every row:
`IsMember` (always `Non Member`, i.e. `0` after processing, because the pharmacy did not use the POS
membership feature), `TaxAmount` (always `0%`, because tax is accounted for outside this report),
`PromoDiscountPct` (always `0%`) and `AdditionalFee` (always `0`). Likewise, `Status` in the Stock
tables is always `Aktif`. They are retained so that the schema matches the POS export.

**Dropped in Processed** (zero or near-zero fill rate; `PatientID` also on PII grounds)

`PrescriptionNumber`, `PatientID`, `DoctorID`, `SalespersonID`, `SalesPromo`, `PromoName`, `TaxInvoiceNumber`

## Column translation reference — Stock

**Indonesian → English (Raw column names)**

| Indonesian | English |
|---|---|
| No. | RowNumber |
| Tanggal | DateTime |
| Gudang | Warehouse |
| Kode Obat | DrugCode |
| Nama Obat | DrugName |
| No. Bukti | DocumentNumber |
| Keterangan | TransactionDescription |
| Stok Awal | InitialStock |
| Masuk | StockIn |
| Keluar | StockOut |
| Sisa Stok | RemainingStock |
| Golongan | DrugClass |
| Kategori | Category |
| Jenis Obat | DrugType |
| Status | Status |

**Where Raw and Processed differ** (everything not listed here keeps the same name and same values)

| Raw column | Becomes in Processed |
|---|---|
| DateTime | Split into `Date`, `Year`, `Month`, `Day`, `DayOfWeek`, `Time`, `Hour` |
| TransactionDescription | Free text normalized into `TransactionType`: Penjualan, Mutasi, Stokopname, Import Stokopname, Import Data Obat, Tambah Master Obat, Retur, Test Entry, or `Pembelian (Supplier_xxx)` (purchases keep an anonymized supplier code in parentheses; 133 distinct values). Over 70 spelling variants of "Mutasi" were merged into the single value `Mutasi`. `Retur` covers both sales returns (stock in, 758 rows) and purchase returns (stock out, 28 rows); the direction can be read from `StockIn` and `StockOut`. The 54 rows labelled `Pembelian (Unknown Supplier)` are not purchases with a missing supplier: 53 are reversal entries the POS creates when a purchase invoice is deleted ("... telah di hapus", recorded as stock out) and one is a "Tambah Master Obat dari Pembelian" entry. |
| InitialStock, StockIn, StockOut, RemainingStock | `"17 Fls"` string → integer quantity (negative stock levels such as `"-10 Tab"` are kept), with the unit split into its own `Unit` column |

**Dropped in Processed**

`Warehouse`. In the Raw file it only tags the storage location a movement was booked in at the same
pharmacy: `Apotek` (the sales floor, 742,242 rows) or `Gudang Obat 1` (a storage room upstairs, 61,785
rows, from July 2023). It is not carried into the Processed file. **Note:** each row's `InitialStock` and
`RemainingStock` is still the balance of the location the movement was booked in, so for products held in
both locations the two balances are interleaved in `stock_processed.csv`. To follow a continuous balance
per location, re-attach `Warehouse` from the Raw file:

```python
raw = pd.read_csv("raw_dataset/stock_raw.csv", usecols=["RowNumber", "Warehouse"])
stock = pd.read_csv("processed_dataset/stock_processed.csv").merge(raw, on="RowNumber")
```

## Days without records
The sales file has no records on 8 calendar days: 1 January 2023, 2024 and 2025; Eid al-Fitr
(22 April 2023, 10 April 2024, 31 March 2025); and 9–10 October 2025 (pharmacy closed for a
staff event). The stock file has no records on the first six of these dates only.

## Known data characteristics

- **Units.** Quantities are recorded in each product's own selling unit (`Tab`, `Strip`, `Fls`, `Box`, ...).
  Totals summed across products mix units; use the `Unit` column for per-product analysis.
- **Sparse classification.** `DrugClass` is unclassified (`-`) on 99.7% of processed sales lines, and
  `Category` is `-` on 17.5%.
- **Batch and expiry fields** are as entered in the POS. When new stock is received, staff do not always
  enter the actual batch and expiry date, so the previously stored values are often left unchanged. As a
  result, `ExpiryDate` may be outdated: 9,572 processed sales lines show an expiry date earlier than the
  sale date, a few dates are implausible (e.g. year 2123), and placeholder batch codes occur (`SW` on
  65,372 and `-` on 4,111 processed sales lines). Treat `BatchNumber` and `ExpiryDate` as indicative and
  validate them before any expiry-related analysis.
- **Negative stock.** 2,132 processed stock rows have a negative `RemainingStock`, because the POS lets a
  sale be recorded before the matching transfer, purchase or stock take is entered. These periods usually
  last minutes (the longest about six days), and none is still negative at the end of 2025.
- **Stock-take spikes.** Stock movements in July 2023 are dominated by stock-take adjustments (mainly on
  8, 9 and 16 July) made when the second storage location (`Gudang Obat 1`) came into use on 5 July 2023.
  A smaller stock-take spike occurs on 14 August 2025. These show up as outflow peaks in daily and monthly totals.
- **Shift labels.** On 385 processed sales lines, the date inside the original shift label is different
  from the transaction date.

## Personally identifiable information (PII)

The following columns contained PII in the original export and were anonymized to sequential ID
codes (e.g. `Cashier_001`, `Patient_001`) before this dataset was compiled: cashier names, patient
names, and salesperson names. The doctor-name column (`DoctorID`) goes through the same step but is
empty in this export. In the Stock export, the POS also writes the customer's name into the free-text
`TransactionDescription` of some sales (`...,Pasien :<name>`); these names
are replaced by the same `Patient_xxx` ID that the person has in the Sales file. Supplier names in the
purchase and purchase-return descriptions (`Pembelian Dari <supplier> dengan no faktur : ...`) are
replaced by `Supplier_xxx` codes, so that the suppliers do not reveal the pharmacy's location. The
suppliers' own invoice numbers on purchase, purchase-return and deleted-purchase rows (`DocumentNumber`
and the "no faktur" text) are replaced by stable `PINV_xxxxxx` codes, because staff often typed supplier
names or branch/place codes into them; the same invoice always has the same code, so rows of one delivery
still group together and returns or deletions still match the purchase they refer to. A few other
values that would reveal the pharmacy's location (for example, a place name in one distributor name
recorded under `Manufacturer`) were generalized using a private replacement list. The mapping
between original names and anonymized IDs is kept in a private file
(`_PRIVATE_anonymization_map.csv`) that is **not** included in this public repository.

## Category exclusions

Three non-pharmaceutical product categories present in the original POS export — Alkes (medical
equipment), Baby (baby products), and Minuman (beverages) — fall outside the scope of this
dataset and are excluded from the Processed version. They remain present in the Raw version.

## Citation

Please cite the accompanying Data in Brief article when using this dataset. See the article for
full authorship, funding, and ethics information.
