"""Static catalogs: new stores, new drugs, holiday calendar.

New drugs are generic molecules (no brands). Each points at a Kaggle "template" drug whose
fitted seasonality and illness response it inherits (with jitter); `responds` overrides the
template's illness drivers where the molecule obviously differs.
"""
from __future__ import annotations

# ---------------------------------------------------------------- stores
# Kaggle store names reference real chains, so names are dropped and only a generic type is kept.
KAGGLE_STORE_TYPE = {
    "S01": "chain", "S02": "govt_generic", "S03": "chain", "S04": "independent",
    "S05": "independent", "S06": "govt_generic", "S07": "chain", "S08": "chain",
    "S09": "chain", "S10": "govt_generic", "S11": "independent", "S12": "hospital",
    "S13": "independent", "S14": "govt_generic", "S15": "independent", "S16": "hospital",
}

# 3 new stores per region: (city, state, type)
NEW_STORES = {
    "West": [("Mumbai", "Maharashtra", "chain"), ("Nagpur", "Maharashtra", "independent"),
             ("Ahmednagar", "Maharashtra", "govt_generic")],
    "South": [("Mysuru", "Karnataka", "chain"), ("Mangaluru", "Karnataka", "independent"),
              ("Belagavi", "Karnataka", "hospital")],
    "East": [("Kolkata", "West Bengal", "chain"), ("Siliguri", "West Bengal", "independent"),
             ("Durgapur", "West Bengal", "govt_generic")],
    "South-East": [("Coimbatore", "Tamil Nadu", "chain"), ("Tiruchirappalli", "Tamil Nadu", "independent"),
                   ("Salem", "Tamil Nadu", "govt_generic")],
    "North": [("Gurugram", "Haryana", "chain"), ("Lucknow", "Uttar Pradesh", "independent"),
              ("Ghaziabad", "Uttar Pradesh", "hospital")],
    "East-Central": [("Rourkela", "Odisha", "chain"), ("Berhampur", "Odisha", "independent"),
                     ("Sambalpur", "Odisha", "govt_generic")],
    "South-West": [("Thiruvananthapuram", "Kerala", "chain"), ("Thrissur", "Kerala", "independent"),
                   ("Kannur", "Kerala", "hospital")],
    "North-West": [("Jodhpur", "Rajasthan", "chain"), ("Udaipur", "Rajasthan", "independent"),
                   ("Bikaner", "Rajasthan", "govt_generic")],
}

# Lead time (days) by store type for new stores; Kaggle stores use their weeks * 7.
LEAD_DAYS = {"chain": (4, 7), "independent": (6, 10), "hospital": (14, 21), "govt_generic": (10, 16)}

# Day-of-week demand weights Mon..Sun by store type (0 = closed).
DOW = {
    "chain":        [1.04, 1.00, 0.98, 0.98, 1.00, 1.08, 0.92],
    "independent":  [1.05, 1.00, 1.00, 0.98, 1.02, 1.07, 0.88],
    "hospital":     [1.18, 1.12, 1.08, 1.06, 1.06, 0.85, 0.65],
    "govt_generic": [1.25, 1.10, 1.05, 1.05, 1.08, 1.12, 0.00],
}

# ---------------------------------------------------------------- drugs
# (name, category, template_drug_id, regime, responds_override or None)
# regime: "regular" | "intermittent" | "launch"
NEW_DRUGS = [
    # Antidiabetic
    ("Glimepiride 2mg", "Antidiabetic", "D01", "regular", None),
    ("Gliclazide 80mg", "Antidiabetic", "D01", "regular", None),
    ("Sitagliptin 100mg", "Antidiabetic", "D01", "regular", None),
    ("Vildagliptin 50mg", "Antidiabetic", "D01", "launch", None),
    ("Pioglitazone 15mg", "Antidiabetic", "D01", "regular", None),
    ("Metformin SR 1000mg", "Antidiabetic", "D01", "regular", None),
    ("Insulin Glargine 100IU/ml", "Antidiabetic", "D02", "intermittent", None),
    ("Teneligliptin 20mg", "Antidiabetic", "D01", "launch", None),
    ("Dapagliflozin 10mg", "Antidiabetic", "D01", "launch", None),
    ("Empagliflozin 10mg", "Antidiabetic", "D01", "launch", None),
    ("Voglibose 0.3mg", "Antidiabetic", "D01", "intermittent", None),
    # Antihypertensive / cardiovascular
    ("Losartan 50mg", "Antihypertensive", "D03", "regular", None),
    ("Ramipril 5mg", "Antihypertensive", "D03", "regular", None),
    ("Enalapril 5mg", "Antihypertensive", "D04", "regular", None),
    ("Metoprolol 50mg", "Antihypertensive", "D04", "regular", None),
    ("Atenolol 50mg", "Antihypertensive", "D04", "regular", None),
    ("Nifedipine 20mg", "Antihypertensive", "D04", "regular", None),
    ("Hydrochlorothiazide 12.5mg", "Antihypertensive", "D03", "regular", None),
    ("Olmesartan 20mg", "Antihypertensive", "D03", "regular", None),
    ("Cilnidipine 10mg", "Antihypertensive", "D04", "launch", None),
    ("Bisoprolol 5mg", "Antihypertensive", "D04", "regular", None),
    ("Carvedilol 6.25mg", "Antihypertensive", "D04", "intermittent", None),
    ("Chlorthalidone 12.5mg", "Antihypertensive", "D03", "regular", None),
    ("Furosemide 40mg", "Antihypertensive", "D03", "regular", None),
    ("Spironolactone 25mg", "Antihypertensive", "D03", "intermittent", None),
    ("Rosuvastatin 10mg", "Lipid-lowering", "D05", "regular", None),
    ("Simvastatin 20mg", "Lipid-lowering", "D05", "regular", None),
    ("Fenofibrate 160mg", "Lipid-lowering", "D05", "intermittent", None),
    ("Ezetimibe 10mg", "Lipid-lowering", "D05", "intermittent", None),
    ("Aspirin 75mg", "Cardiovascular", "D05", "regular", None),
    ("Clopidogrel 75mg", "Cardiovascular", "D05", "regular", None),
    ("Warfarin 5mg", "Cardiovascular", "D05", "intermittent", None),
    ("Isosorbide Mononitrate 20mg", "Cardiovascular", "D05", "intermittent", None),
    # Neuro / psych / thyroid
    ("Carbamazepine 200mg", "Antiepileptic", "D06", "regular", None),
    ("Sodium Valproate 200mg", "Antiepileptic", "D06", "regular", None),
    ("Levetiracetam 500mg", "Antiepileptic", "D06", "intermittent", None),
    ("Phenobarbitone 30mg", "Antiepileptic", "D06", "intermittent", None),
    ("Clonazepam 0.5mg", "Antiepileptic", "D06", "intermittent", None),
    ("Levothyroxine 100mcg", "Thyroid", "D07", "regular", None),
    ("Carbimazole 5mg", "Thyroid", "D07", "intermittent", None),
    ("Escitalopram 10mg", "Psychiatric", "D07", "intermittent", None),
    ("Sertraline 50mg", "Psychiatric", "D07", "intermittent", None),
    ("Amitriptyline 10mg", "Psychiatric", "D07", "intermittent", None),
    ("Alprazolam 0.25mg", "Psychiatric", "D07", "regular", None),
    ("Olanzapine 5mg", "Psychiatric", "D07", "intermittent", None),
    # Analgesic / antipyretic
    ("Paracetamol 650mg", "Analgesic/Antipyretic", "D08", "regular", None),
    ("Paracetamol Syrup 125mg/5ml", "Analgesic/Antipyretic", "D08", "regular", None),
    ("Ibuprofen 400mg", "Analgesic/Antipyretic", "D08", "regular", None),
    ("Ibuprofen Syrup 100mg/5ml", "Analgesic/Antipyretic", "D08", "regular", None),
    ("Diclofenac 50mg", "Analgesic/Antipyretic", "D08", "regular", ["chikungunya"]),
    ("Aceclofenac 100mg", "Analgesic/Antipyretic", "D08", "regular", ["chikungunya"]),
    ("Mefenamic Acid 500mg", "Analgesic/Antipyretic", "D08", "regular", None),
    ("Tramadol 50mg", "Analgesic/Antipyretic", "D18", "intermittent", []),
    # GI / rehydration
    ("ORS Low Osmolarity Sachet", "Rehydration", "D09", "regular", None),
    ("Electrolyte Solution 200ml", "Rehydration", "D09", "regular", None),
    ("Racecadotril 100mg", "Antidiarrhoeal", "D09", "launch", ["diarrhoeal"]),
    ("Loperamide 2mg", "Antidiarrhoeal", "D09", "regular", ["diarrhoeal"]),
    ("Ondansetron 4mg", "Antiemetic", "D09", "regular", ["diarrhoeal", "dengue"]),
    ("Domperidone 10mg", "Antiemetic", "D09", "regular", ["diarrhoeal"]),
    ("Omeprazole 20mg", "Proton Pump Inhibitor", "D18", "regular", None),
    ("Rabeprazole 20mg", "Proton Pump Inhibitor", "D18", "regular", None),
    ("Esomeprazole 40mg", "Proton Pump Inhibitor", "D18", "launch", None),
    ("Famotidine 20mg", "Proton Pump Inhibitor", "D18", "regular", None),
    ("Antacid Gel Syrup", "Gastrointestinal", "D18", "regular", None),
    ("Sucralfate 1g", "Gastrointestinal", "D18", "intermittent", None),
    ("Lactulose Syrup", "Gastrointestinal", "D18", "intermittent", None),
    ("Bisacodyl 5mg", "Gastrointestinal", "D18", "intermittent", None),
    # Anti-infectives
    ("Acyclovir 400mg", "Antiviral", "D10", "intermittent", []),
    ("Valacyclovir 500mg", "Antiviral", "D10", "launch", []),
    ("Cefixime 200mg", "Antibiotic", "D12", "regular", ["typhoid", "respiratory"]),
    ("Ciprofloxacin 500mg", "Antibiotic", "D12", "regular", ["typhoid", "diarrhoeal"]),
    ("Ofloxacin 200mg", "Antibiotic", "D12", "regular", ["typhoid", "diarrhoeal"]),
    ("Amoxicillin+Clavulanate 625mg", "Antibiotic", "D11", "regular", None),
    ("Cefuroxime 500mg", "Antibiotic", "D11", "regular", None),
    ("Cephalexin 500mg", "Antibiotic", "D11", "regular", None),
    ("Levofloxacin 500mg", "Antibiotic", "D11", "regular", None),
    ("Norfloxacin 400mg", "Antibiotic", "D12", "intermittent", ["diarrhoeal"]),
    ("Metronidazole 400mg", "Antibiotic", "D09", "regular", ["diarrhoeal"]),
    ("Nitrofurantoin 100mg", "Antibiotic", "D18", "intermittent", []),
    ("Clarithromycin 500mg", "Antibiotic", "D11", "intermittent", None),
    ("Ceftriaxone Injection 1g", "Antibiotic", "D12", "intermittent", None),
    ("Linezolid 600mg", "Antibiotic", "D11", "launch", None),
    ("Amoxicillin Syrup 125mg/5ml", "Antibiotic", "D11", "regular", None),
    ("Azithromycin Syrup 200mg/5ml", "Antibiotic", "D12", "regular", None),
    ("Cotrimoxazole 960mg", "Antibiotic", "D11", "intermittent", None),
    ("Chloroquine 250mg", "Antimalarial", "D15", "regular", None),
    ("Primaquine 7.5mg", "Antimalarial", "D15", "intermittent", None),
    ("Artesunate+SP Combipack", "Antimalarial", "D15", "regular", None),
    ("Quinine 300mg", "Antimalarial", "D15", "intermittent", None),
    ("Fluconazole 150mg", "Antifungal", "D16", "regular", []),
    ("Clotrimazole Cream 1%", "Antifungal", "D16", "regular", []),
    ("Terbinafine 250mg", "Antifungal", "D16", "intermittent", []),
    ("Luliconazole Cream 1%", "Antifungal", "D16", "launch", []),
    ("Rifampicin+Isoniazid FDC", "Antitubercular", "D06", "intermittent", None),
    ("Ethambutol 800mg", "Antitubercular", "D06", "intermittent", None),
    ("Pyrazinamide 750mg", "Antitubercular", "D06", "intermittent", None),
    # Respiratory / allergy
    ("Levocetirizine 5mg", "Antihistamine", "D13", "regular", None),
    ("Fexofenadine 120mg", "Antihistamine", "D13", "launch", None),
    ("Chlorpheniramine 4mg", "Antihistamine", "D13", "regular", None),
    ("Montelukast+Levocetirizine 10/5mg", "Antihistamine", "D14", "regular", None),
    ("Loratadine 10mg", "Antihistamine", "D13", "intermittent", None),
    ("Budesonide Inhaler 200mcg", "Bronchodilator", "D14", "regular", None),
    ("Formoterol+Budesonide Inhaler", "Bronchodilator", "D14", "launch", None),
    ("Montelukast 10mg", "Bronchodilator", "D14", "regular", None),
    ("Doxofylline 400mg", "Bronchodilator", "D14", "regular", None),
    ("Salbutamol Respules 2.5mg", "Bronchodilator", "D14", "intermittent", None),
    ("Ipratropium Inhaler 20mcg", "Bronchodilator", "D14", "intermittent", None),
    ("Ambroxol Syrup", "Cough Suppressant", "D19", "regular", None),
    ("Guaifenesin Syrup", "Cough Suppressant", "D19", "regular", None),
    ("Levocloperastine Syrup", "Cough Suppressant", "D19", "launch", None),
    ("Bromhexine 8mg", "Cough Suppressant", "D19", "regular", None),
    ("Xylometazoline Nasal Drops", "Cough Suppressant", "D19", "regular", ["flu"]),
    # Supplements
    ("Vitamin D3 60000IU", "Supplement", "D18", "regular", []),
    ("Calcium+Vitamin D3 500mg", "Supplement", "D18", "regular", []),
    ("Iron+Folic Acid", "Supplement", "D18", "regular", []),
    ("Vitamin B-Complex", "Supplement", "D18", "regular", []),
    ("Multivitamin Tablet", "Supplement", "D18", "regular", []),
    ("Folic Acid 5mg", "Supplement", "D18", "intermittent", []),
    ("Methylcobalamin 1500mcg", "Supplement", "D18", "launch", []),
    ("Vitamin C 500mg", "Supplement", "D17", "regular", ["flu", "dengue"]),
    # Dermatology / eye
    ("Calamine Lotion", "Dermatological", "D16", "intermittent", []),
    ("Permethrin Cream 5%", "Dermatological", "D16", "intermittent", []),
    ("Mupirocin Ointment 2%", "Dermatological", "D18", "intermittent", []),
    ("Moxifloxacin Eye Drops", "Ophthalmic", "D16", "regular", []),
    ("Carboxymethylcellulose Eye Drops", "Ophthalmic", "D18", "intermittent", []),
    # Hormonal / other
    ("Prednisolone 10mg", "Corticosteroid", "D18", "regular", []),
    ("Dexamethasone 4mg", "Corticosteroid", "D18", "intermittent", []),
    ("Hydroxychloroquine 200mg", "Immunomodulator", "D18", "intermittent", []),
    ("Methotrexate 2.5mg", "Immunomodulator", "D18", "intermittent", []),
    ("Tamsulosin 0.4mg", "Urological", "D18", "intermittent", []),
    ("Allopurinol 100mg", "Antigout", "D18", "intermittent", []),
]

# Launch dates (first chain-level availability) for the "launch" regime, in catalog order.
# A spread from "a year of history" to "launched inside the sealed window".
LAUNCH_DATES = [
    "2024-06-10", "2024-09-16", "2025-01-13", "2025-03-03",
    "2025-05-19", "2025-07-07", "2025-08-18", "2025-09-22", "2025-10-13",
    "2025-11-03", "2025-11-17", "2025-11-24", "2025-12-08", "2025-12-15",
]

# ---------------------------------------------------------------- holidays
# (date, name, regions or None for national). Dates are the gazetted / observed dates.
ALL = None
HOLIDAYS = [
    ("2023-12-25", "Christmas", ALL),
    ("2024-01-15", "Pongal", ["South-East"]),
    ("2024-01-26", "Republic Day", ALL),
    ("2024-03-25", "Holi", ["North", "North-West", "West", "East-Central"]),
    ("2024-04-09", "Ugadi", ["South"]),
    ("2024-04-11", "Eid al-Fitr", ALL),
    ("2024-08-15", "Independence Day", ALL),
    ("2024-09-07", "Ganesh Chaturthi", ["West"]),
    ("2024-09-15", "Onam", ["South-West"]),
    ("2024-10-02", "Gandhi Jayanti", ALL),
    ("2024-10-11", "Durga Puja", ["East", "East-Central"]),
    ("2024-10-12", "Dussehra", ALL),
    ("2024-10-31", "Diwali", ALL),
    ("2024-12-25", "Christmas", ALL),
    ("2025-01-14", "Pongal", ["South-East"]),
    ("2025-01-26", "Republic Day", ALL),
    ("2025-03-14", "Holi", ["North", "North-West", "West", "East-Central"]),
    ("2025-03-30", "Ugadi", ["South"]),
    ("2025-03-31", "Eid al-Fitr", ALL),
    ("2025-08-15", "Independence Day", ALL),
    ("2025-08-27", "Ganesh Chaturthi", ["West"]),
    ("2025-09-05", "Onam", ["South-West"]),
    ("2025-09-30", "Durga Puja", ["East", "East-Central"]),
    ("2025-10-02", "Gandhi Jayanti / Dussehra", ALL),
    ("2025-10-20", "Diwali", ALL),
    ("2025-12-25", "Christmas", ALL),
]
HOLIDAY_DEMAND_MULT = 0.60      # open stores see fewer prescriptions on a holiday
PRE_HOLIDAY_MULT = 1.15         # stocking up the day before
