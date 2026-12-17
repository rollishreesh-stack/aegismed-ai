import os
import math
import json
import sqlite3
import traceback
import urllib.request
import urllib.error
from flask import Flask, request, redirect, url_for, session, flash, render_template_string, Response
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "aerolung_absolute_sync_2026")
DB_NAME = "aerolung_database.db"

# ==========================================
# 1. DATABASE INITIALIZATION
# ==========================================
def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users 
                 (id INTEGER PRIMARY KEY, username TEXT UNIQUE, password TEXT, role TEXT)''')
    
    c.execute("SELECT * FROM users WHERE username='admin'")
    if not c.fetchone():
        hashed_pw = generate_password_hash(os.environ.get('AEGIS_ADMIN_PASSWORD') or 'admin2026')
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", 
                  ('admin', hashed_pw, 'System Architect'))
    conn.commit()
    conn.close()

init_db()

# ==========================================
# 1A. NEXT-GENERATION PLATFORM SERVICES
# ==========================================
def init_advanced_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS simulation_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        username TEXT,
        created_at TEXT NOT NULL,
        preset_id TEXT,
        condition TEXT,
        vt REAL, rr REAL, pip REAL, pplat REAL, peep REAL, fio2 REAL,
        compliance REAL, resistance REAL, vd_vt REAL, shunt REAL,
        ph REAL, paco2 REAL, pao2 REAL, hco3 REAL, minute_vent REAL,
        acid_base_status TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT,
        event TEXT NOT NULL, details TEXT, created_at TEXT NOT NULL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS clinical_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL, title TEXT, note_text TEXT, result_json TEXT
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_history_user_time ON simulation_history(user_id, created_at DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_audit_user_time ON audit_log(user_id, created_at DESC)")
    c.execute("""CREATE TABLE IF NOT EXISTS case_journal (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL, tag TEXT DEFAULT 'learning', created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_journal_user_time ON case_journal(user_id, created_at DESC)")
    conn.commit()
    conn.close()

init_advanced_db()

# ==========================================
# 1B. NEXUS MISSION SCENARIOS
# ==========================================
NEXUS3_SCENARIOS = [
    {
        "id": "silent_hypoxemia",
        "title": "Silent Hypoxemia",
        "subtitle": "Oxygenation challenge • interpret telemetry before acting",
        "difficulty": "Advanced",
        "accent": "cyan",
        "preset": "pneumonia"
    },
    {
        "id": "obstructive_crisis",
        "title": "Obstructive Crisis",
        "subtitle": "High resistance • recognize the waveform pattern",
        "difficulty": "Expert",
        "accent": "purple",
        "preset": "asthma"
    },
    {
        "id": "stiff_lung",
        "title": "Stiff Lung Protocol",
        "subtitle": "Low compliance • pressure protection challenge",
        "difficulty": "Expert",
        "accent": "amber",
        "preset": "ards"
    },
    {
        "id": "dead_space",
        "title": "Dead-Space Signal",
        "subtitle": "Perfusion mismatch • detect the pattern",
        "difficulty": "Advanced",
        "accent": "rose",
        "preset": "pe"
    },
    {
        "id": "restrictive",
        "title": "Restrictive Mechanics",
        "subtitle": "Reduced compliance • distinguish pressure from volume",
        "difficulty": "Intermediate",
        "accent": "emerald",
        "preset": "fibrosis"
    }
]

def _now_iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def _login_required():
    return 'user_id' in session

def _audit(event, details=''):
    if not _login_required():
        return
    conn = sqlite3.connect(DB_NAME)
    conn.execute("INSERT INTO audit_log (user_id, username, event, details, created_at) VALUES (?, ?, ?, ?, ?)",
                 (session.get('user_id'), session.get('username'), event, details, _now_iso()))
    conn.commit()
    conn.close()

def _save_simulation(result, inputs):
    if not _login_required():
        return
    conn = sqlite3.connect(DB_NAME)
    conn.execute("""INSERT INTO simulation_history
        (user_id, username, created_at, preset_id, condition, vt, rr, pip, pplat, peep, fio2,
         compliance, resistance, vd_vt, shunt, ph, paco2, pao2, hco3, minute_vent, acid_base_status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (session.get('user_id'), session.get('username'), _now_iso(), result.get('preset_id'),
         result.get('ai_condition'), inputs.get('vt_input'), inputs.get('rr'), inputs.get('pip'),
         inputs.get('pplat'), inputs.get('peep'), inputs.get('fio2'), result.get('compliance'),
         result.get('resistance'), result.get('vd_vt'), result.get('shunt'), result.get('ph'),
         result.get('paco2'), result.get('pao2'), result.get('hco3'), result.get('minute_vent'),
         result.get('acid_base_status')))
    conn.commit()
    conn.close()

# ==========================================
# 2. STRICT PATHOLOGY DATABASE & MATH ENGINE
# ==========================================

DISEASE_PROFILES = {
    "healthy": {
        "condition": "Stable Pulmonary Homeostasis",
        "description": "The patient demonstrates stable pulmonary homeostasis with intact ventilatory mechanics, optimal airway caliber, and unimpeded alveolar-capillary gas exchange. Thoracic cage compliance and lung parenchymal elasticity are within normal physiological bounds. There is no evidence of intrapulmonary shunting, airflow obstruction, or diffusion defects. The work of breathing is minimal, and the neuromuscular pump is fully functional, maintaining an ideal acid-base equilibrium.",
        "solutions": [
            "Maintain current baseline respiratory support and ambient room air settings.",
            "Continuously monitor spontaneous breathing trials (SBT) if mechanical ventilation is active.",
            "Assess readiness for immediate extubation or weaning protocols based on clinical criteria.",
            "Perform routine pulmonary hygiene and check vital sign trends every 4 hours."
        ]
    },
    "ards": {
        "condition": "Severe Acute Respiratory Distress Syndrome",
        "description": "The clinical picture is highly indicative of severe acute respiratory distress syndrome (ARDS), characterized by diffuse alveolar damage, profound inflammatory exudate accumulation, and surfactant inactivation. This results in critically low static lung compliance and massive intrapulmonary right-to-left shunting. Refractory hypoxemia is driven by alveolar flooding and atelectasis, rendering large lung zones completely unventilated yet perfused, vastly increasing the alveolar-arterial oxygen gradient.",
        "solutions": [
            "Implement ultra-protective lung ventilation targeting a tidal volume of 4-6 mL/kg of Predicted Body Weight (PBW).",
            "Maintain plateau pressures strictly below 30 cmH2O and driving pressure below 15 cmH2O to prevent barotrauma.",
            "Titrate high positive end-expiratory pressure (PEEP) utilizing the ARDSNet high-PEEP table to recruit collapsed alveoli.",
            "Initiate early prone positioning for 16-24 hours per day to optimize ventilation-perfusion (V/Q) matching.",
            "Consider continuous neuromuscular blockade (paralysis) to eliminate patient-ventilator dyssynchrony.",
            "Institute a strict, conservative fluid management strategy to minimize secondary pulmonary hydrostatic edema."
        ]
    },
    "copd": {
        "condition": "End-Stage COPD / Emphysema",
        "description": "The presentation reflects severe airflow obstruction and parenchymal destruction consistent with an acute exacerbation of end-stage chronic obstructive pulmonary disease (COPD) and emphysema. Loss of elastic recoil and terminal airway collapse during expiration cause critical dynamic hyperinflation and air trapping. This manifests as highly elevated airway resistance and the generation of intrinsic positive end-expiratory pressure (Auto-PEEP), which severely increases the mechanical work required to trigger a breath and leads to chronic respiratory acidosis with metabolic compensation.",
        "solutions": [
            "Administer continuous or frequent scheduled nebulized short-acting beta-agonists (Albuterol) and anticholinergics (Ipratropium).",
            "Initiate systemic intravenous corticosteroids (e.g., Methylprednisolone 40-60mg) to reduce bronchial mucosal inflammation.",
            "Apply external PEEP cautiously, titrating to approximately 70-80% of measured Auto-PEEP to reduce the work of triggering.",
            "Prolong the expiratory time by reducing the respiratory rate and increasing the peak inspiratory flow rate.",
            "Target a permissive hypercapnia strategy, accepting an elevated PaCO2 as long as arterial pH remains above 7.20.",
            "Maintain a strict oxygenation target (SpO2 88-92%) to safeguard the patient's hypoxic respiratory drive."
        ]
    },
    "asthma": {
        "condition": "Status Asthmaticus",
        "description": "This presentation represents status asthmaticus—an acute, life-threatening bronchospastic crisis refractory to initial conventional therapy. Severe smooth muscle constriction, bronchial wall edema, and tenacious mucus plugging create extreme airway resistance. Expiratory airflow is critically choked, precipitating rapid dynamic hyperinflation and severe air trapping. The mechanical burden threatens respiratory muscle fatigue, progressing from an initial respiratory alkalosis to a catastrophic, uncompensated respiratory and metabolic acidosis.",
        "solutions": [
            "Initiate continuous nebulized Albuterol combined with scheduled hourly Ipratropium bromide.",
            "Administer immediate systemic high-dose corticosteroids intravenously (e.g., Methylprednisolone 60-125mg).",
            "Provide intravenous Magnesium Sulfate (2g infused over 20 minutes) to induce rapid bronchial smooth muscle relaxation.",
            "Optimize ventilator settings to allow a prolonged expiratory phase (low respiratory rate, high inspiratory flow, I:E ratio 1:4 or greater).",
            "Monitor closely for auto-PEEP, barotrauma, and hemodynamic collapse due to increased intrathoracic pressure.",
            "Prepare for continuous intravenous bronchodilator infusions or inhaled volatile anesthetics if the condition remains refractory."
        ]
    },
    "fibrosis": {
        "condition": "Advanced Pulmonary Fibrosis",
        "description": "The clinical markers indicate advanced idiopathic pulmonary fibrosis, a chronic fibrosing interstitial pneumonia causing architectural distortion and dense parenchymal scarring. Lung tissue is profoundly stiff and non-compliant, severely restricting lung volumes. The alveolar-capillary membrane is significantly thickened, drastically impairing diffusion capacity and causing exertional hypoxemia. Gas exchange is limited by restrictive mechanics, where even small tidal volumes generate high plateau pressures.",
        "solutions": [
            "Utilize low tidal volume ventilation strategies carefully adjusted for a severe restrictive defect.",
            "Maintain plateau pressures strictly below 30 cmH2O to prevent barotrauma to fragile, scarred parenchymal tissues.",
            "Titrate PEEP with extreme caution, as high pressures may cause alveolar overdistension without recruiting fibrotic tissue.",
            "Provide high-flow supplemental oxygen therapy to compensate for severe alveolar-capillary diffusion barriers.",
            "Evaluate the patient for an acute exacerbation of interstitial lung disease (AE-ILD) and consider pulse-dose methylprednisolone.",
            "Maintain an optimized fluid balance to avoid any superimposed hydrostatic pulmonary edema."
        ]
    },
    "pe": {
        "condition": "Massive Pulmonary Embolism",
        "description": "The presentation represents a catastrophic, massive pulmonary embolism causing acute mechanical obstruction of the pulmonary arterial bed. This creates an extreme alveolar dead-space (Vd/Vt) anomaly where substantial portions of the lung are well-ventilated but completely unperfused. The sudden increase in pulmonary vascular resistance triggers acute right ventricular (RV) afterload strain, leading to RV dilation, systemic hypotension, severe ventilation-perfusion mismatch, and critical tissue hypoxia.",
        "solutions": [
            "Initiate immediate systemic anticoagulation with an intravenous Unfractionated Heparin bolus followed by a continuous infusion.",
            "Evaluate candidacy for systemic thrombolytic therapy (e.g., alteplase) or catheter-directed embolectomy if hemodynamically unstable.",
            "Provide cautious vasopressor support (Norepinephrine or Epinephrine) to maintain systemic blood pressure and RV perfusion.",
            "Avoid aggressive fluid resuscitation, as volume overloading the failing right ventricle can worsen septal shift and decrease cardiac output.",
            "Deliver 100% supplemental high-flow oxygen to promote pulmonary vasodilation and minimize hypoxic vasoconstriction.",
            "Avoid positive pressure ventilation if possible; if required, keep airway pressures extremely low to protect RV afterload."
        ]
    },
    "pneumonia": {
        "condition": "Severe Lobar Pneumonia",
        "description": "The patient exhibits severe lobar pneumonia, characterized by acute inflammatory consolidation of the alveolar spaces with purulent exudate, red blood cells, and fibrin. This localized alveolar filling prevents ventilation of the affected segments while perfusion persists, creating a severe localized right-to-left intrapulmonary shunt. The resulting ventilation-perfusion mismatch causes marked hypoxemia and increases the work of breathing, coupled with systemic signs of infection and tissue inflammation.",
        "solutions": [
            "Initiate empiric broad-spectrum intravenous antibiotic therapy within 1 hour of presentation.",
            "Implement aggressive pulmonary hygiene, including frequent suctioning, chest physiotherapy, and therapeutic mobilization.",
            "Utilize moderate PEEP (8-12 cmH2O) to recruit atelectatic alveoli adjacent to the consolidation zone.",
            "Position the patient 'good lung down' to optimize gravity-dependent blood flow to better-ventilated lung regions.",
            "Provide targeted fluid resuscitation guided by hemodynamic monitoring to address sepsis without worsening alveolar flooding.",
            "Monitor serial inflammatory markers, lactic acid, and chest radiographs to evaluate treatment efficacy."
        ]
    },
    "neuro": {
        "condition": "Neuromuscular Pump Failure",
        "description": "The data demonstrates acute neuromuscular pump failure, where the intrinsic mechanics of the lung parenchyma and airways are normal, but the mechanical apparatus of ventilation is failing. Impaired neural drive or diaphragmatic weakness leads to a critical drop in minute ventilation. This failure to clear metabolic carbon dioxide results in progressive hypercapnic respiratory failure, respiratory acidosis, and secondary micro-atelectasis due to a chronic lack of deep sigh breaths.",
        "solutions": [
            "Provide immediate full mechanical ventilatory support (Volume Control or Pressure Support) to assume the work of breathing.",
            "Perform serial measurements of Negative Inspiratory Force (NIF), Vital Capacity (VC), and Maximal Inspiratory Pressure (MIP).",
            "Investigate and treat the underlying etiology (e.g., Guillain-Barré flare, Myasthenia Gravis crisis, ALS progression, or toxin exposure).",
            "Initiate aggressive pulmonary toilet and assisted cough techniques to clear secretions and prevent secondary hypostatic pneumonia.",
            "Maintain strict aspiration precautions and evaluate swallowing function before any oral intake.",
            "Avoid respiratory depressant medications (e.g., sedatives, narcotics) unless the airway is fully secured."
        ]
    },
    "obesity": {
        "condition": "Obesity Hypoventilation Syndrome",
        "description": "The physiological parameters match Obesity Hypoventilation Syndrome (Pickwickian syndrome). Extreme adiposity on the chest wall and abdomen acts as a severe restrictive load, drastically reducing chest wall compliance. This extrinsic load increases intra-abdominal pressure, elevates the diaphragm, and causes widespread basal micro-atelectasis. The increased respiratory workload leads to chronic nocturnal hypoventilation, blunted central respiratory drive, diurnal hypercapnia, and secondary polycythemia.",
        "solutions": [
            "Utilize high baseline PEEP (12-16 cmH2O) to counteract extrinsic chest wall weight and recruit collapsed basal alveoli.",
            "Position the patient in a reverse Trendelenburg or semi-fowler's position to relieve diaphragmatic pressure from abdominal mass.",
            "Calculate all ventilator tidal volumes strictly based on Ideal Body Weight (IBW) rather than actual body weight.",
            "Transition to Non-Invasive Positive Pressure Ventilation (BiPAP) with high expiratory pressures during periods of stability.",
            "Monitor for signs of pulmonary hypertension and right ventricular failure (cor pulmonale) secondary to chronic hypoxia.",
            "Implement a controlled, long-term multidisciplinary weight management and nutritional support plan."
        ]
    },
    "pneumothorax": {
        "condition": "Tension Pneumothorax",
        "description": "This is a catastrophic, acute clinical emergency representing a tension pneumothorax. A one-way valve leak in the visceral or parietal pleura allows air to enter the pleural space during inspiration but prevents its escape during expiration. The progressive accumulation of trapped air creates positive intrapleural pressure, completely collapsing the ipsilateral lung, shifting the mediastinum, compressing the vena cava, and causing immediate hemodynamic shock and severe hypoxemia.",
        "solutions": [
            "PERFORM IMMEDIATE needle decompression using a large-bore angiocatheter in the 2nd intercostal space at the midclavicular line.",
            "Prepare immediately for the insertion of a formal tube thoracostomy (chest tube) connected to a water-seal suction system.",
            "Disconnect the patient briefly from positive pressure ventilation if hemodynamic collapse is imminent to reduce intrathoracic pressure.",
            "Administer 100% supplemental oxygen to accelerate the reabsorption of intrapleural nitrogen.",
            "Obtain a stat post-procedure portable chest X-ray to confirm lung re-expansion and correct tube placement.",
            "Monitor chest tube drainage output and check the system for persistent air leaks or fluid blockages."
        ]
    },
    "edema": {
        "condition": "Cardiogenic Pulmonary Edema",
        "description": "The presentation is classic for acute cardiogenic pulmonary edema, driven by a rapid rise in left ventricular end-diastolic pressure (LVEDP) and secondary pulmonary venous hypertension. This elevates capillary hydrostatic pressure above plasma oncotic pressure, forcing fluid across the alveolar-capillary barrier into the interstitium and alveoli. The result is rapid alveolar flooding, lost compliance, severe V/Q mismatch, and an exhausting workload of breathing.",
        "solutions": [
            "Apply immediate Non-Invasive Positive Pressure Ventilation (CPAP or BiPAP) to increase alveolar pressure and drive fluid back into the vasculature.",
            "Administer rapid-acting intravenous loop diuretics (e.g., Furosemide) to reduce circulating intravascular volume.",
            "Initiate intravenous Nitroglycerin titration to decrease preload and afterload, reducing the workload on the failing left ventricle.",
            "Provide supplemental oxygen to maintain adequate tissue oxygenation while active diuresis takes effect.",
            "Obtain an urgent 12-lead ECG, troponins, and an echocardiogram to evaluate for acute myocardial infarction or structural dysfunction.",
            "Monitor urine output, serum electrolytes, and renal function closely during aggressive fluid clearance."
        ]
    },
    "cf": {
        "condition": "Cystic Fibrosis Exacerbation",
        "description": "This exacerbation is characterized by severe airflow obstruction driven by thick, desiccated, and purulent mucous secretions plugging the bronchial tree. The underlying defect in the CFTR protein leads to dehydrated airway surfaces, impairing mucociliary clearance and facilitating chronic polymicrobial endobronchial infections. The combined effect of mucus plugging, airway inflammation, and progressive bronchiectasis causes extremely high airway resistance and patchy, profound gas exchange defects.",
        "solutions": [
            "Deliver aggressive inhaled mucolytics (e.g., Dornase alfa or hypertonic saline) to decrease sputum viscosity.",
            "Intensify chest physiotherapy and high-frequency chest wall oscillation to mobilize tenacious distal airway secretions.",
            "Administer targeted, dual-coverage intravenous antibiotics guided by recent prior sputum culture sensitivities.",
            "Optimize nutritional support and pancreatic enzyme replacement to maintain metabolic demands during the acute infectious exacerbation.",
            "Monitor closely for the development of hemoptysis or pneumothorax, both common complications of advanced cystic fibrosis.",
            "Provide systemic corticosteroids if there is evidence of an allergic bronchopulmonary aspergillosis (ABPA) flare."
        ]
    },
    "kypho": {
        "condition": "Severe Kyphoscoliosis Decompensation",
        "description": "This represents acute-on-chronic respiratory failure secondary to severe structural kyphoscoliosis. The gross anatomical deformity of the thoracic spine and rib cage significantly restricts chest wall compliance and limits maximum lung expansion. Over time, the inefficient mechanics of breathing lead to chronic alveolar hypoventilation, micro-atelectasis, and ultimately chronic hypercapnia, which is now acutely decompensated.",
        "solutions": [
            "Utilize Non-Invasive Positive Pressure Ventilation (BiPAP) as the primary modality to unload the fatigued respiratory musculature.",
            "Titrate external PEEP to overcome the substantial restrictive forces imposed by the deformed thoracic cage.",
            "Aggressively treat any underlying trigger for the decompensation, such as a mild respiratory tract infection or fluid overload.",
            "Monitor arterial blood gases carefully, recognizing that this patient likely has a baseline compensated chronic respiratory acidosis.",
            "Implement assisted cough techniques (e.g., mechanical insufflation-exsufflation) as the deformed chest limits natural cough efficacy.",
            "Avoid excessive sedation which can further blunt the patient's already compromised respiratory drive."
        ]
    },
    "bronch": {
        "condition": "Acute Bronchiectasis Exacerbation",
        "description": "The presentation aligns with an acute exacerbation of severe bronchiectasis. Chronic transmural infection and inflammation have led to the permanent pathological dilation, flaccidity, and scarring of the medium-sized bronchi. These deformed airways pool massive volumes of purulent secretions and collapse easily during expiration, causing immense airway resistance, severe dynamic hyperinflation, and recurrent localized infections.",
        "solutions": [
            "Implement rigorous and frequent pulmonary toilet to clear pooled purulent sputum from the dilated airways.",
            "Initiate broad-spectrum or culture-directed intravenous antibiotics tailored to typical colonizing organisms like H. influenzae or Pseudomonas.",
            "Maintain low ventilator respiratory rates with prolonged expiratory times to mitigate the high risk of dynamic hyperinflation and Auto-PEEP.",
            "Utilize oscillatory positive expiratory pressure (OPEP) therapy to enhance secretion mobilization.",
            "Monitor for massive hemoptysis resulting from hypertrophied, fragile bronchial arteries lining the dilated airways.",
            "Ensure adequate systemic hydration to prevent further desiccation of airway secretions."
        ]
    },
    "mild_ards": {
        "condition": "Early / Mild ARDS",
        "description": "The clinical profile suggests the early, exudative phase of mild Acute Respiratory Distress Syndrome (ARDS). Alveolar macrophages have initiated a localized inflammatory cascade, leading to early capillary endothelial leak and interstitial edema. While compliance is only beginning to decrease, the resulting hypoxemia and stretch-receptor activation drive intense tachypnea, creating an acute respiratory alkalosis before progressing to full alveolar flooding.",
        "solutions": [
            "Maintain strict vigilance for rapid clinical deterioration toward moderate or severe ARDS phenotypes.",
            "Initiate early lung-protective ventilation (6-8 mL/kg PBW) to minimize ventilator-induced lung injury (VILI).",
            "Apply moderate prophylactic PEEP (8-10 cmH2O) to prevent early basilar alveolar decruitment and atelectrauma.",
            "Implement a conservative fluid management strategy immediately to limit hydrostatic progression of the capillary leak.",
            "Aggressively identify and treat the underlying trigger (e.g., pneumonia, sepsis, aspiration, or pancreatitis).",
            "Track the PaO2/FiO2 ratio and compliance mechanics every 4-6 hours."
        ]
    },
    "atelectasis": {
        "condition": "Major Lobar Atelectasis",
        "description": "The data confirms a major lobar atelectasis, representing the acute collapse and volume loss of an entire lung lobe. This is commonly driven by a proximal mucus plug, tumor, or foreign body obstructing the bronchus, leading to complete resorption of distal alveolar gas. The loss of aerated volume causes an acute drop in overall lung compliance and creates a distinct intrapulmonary right-to-left shunt, manifesting as refractory hypoxemia.",
        "solutions": [
            "Perform immediate therapeutic bronchoscopy to visually identify and extract the obstructing endobronchial mucus plug or lesion.",
            "Initiate aggressive chest physiotherapy, postural drainage, and targeted suctioning.",
            "Apply alveolar recruitment maneuvers using transient high-PEEP applications if hemodynamically tolerated.",
            "Encourage deep breathing exercises, incentive spirometry, and early mobilization in non-intubated patients.",
            "Position the patient with the 'good lung down' to optimize gravity-dependent blood flow to better-ventilated lung regions.",
            "Ensure adequate humidification of inspired gases to prevent further drying and impaction of secretions."
        ]
    },
    "flail": {
        "condition": "Flail Chest / Blunt Thoracic Trauma",
        "description": "The physiological derangement points to a flail chest segment secondary to massive blunt thoracic trauma. Multiple contiguous ribs fractured in two or more places have decoupled a segment of the chest wall from the bony thorax. This segment moves paradoxically—inward during inspiration and outward during expiration. The underlying pulmonary contusion and severe mechanical pain drastically limit tidal volumes, causing hypoventilation, shunting, and rapid clinical deterioration.",
        "solutions": [
            "Provide immediate positive pressure ventilation (Non-invasive or Invasive) to act as a 'pneumatic splint', stabilizing the flail segment.",
            "Administer optimal, aggressive multi-modal analgesia, strongly considering a thoracic epidural or regional nerve blocks.",
            "Treat the inevitably co-existing underlying pulmonary contusion with careful, volume-restricted fluid management.",
            "Ensure rigorous clearance of airway blood and secretions, as pain severely limits the patient's natural cough mechanism.",
            "Consult thoracic surgery for potential surgical rib fixation (osteosynthesis) if failure to wean from the ventilator occurs.",
            "Continuously monitor for the delayed development of tension pneumothorax or hemothorax."
        ]
    },
    "p_htn": {
        "condition": "Pulmonary Hypertension / Cor Pulmonale",
        "description": "This condition is marked by severe pulmonary arterial hypertension, which may be idiopathic or secondary to chronic lung disease. A massive increase in pulmonary vascular resistance imposes critical afterload on the right ventricle, eventually culminating in right-sided heart failure (Cor Pulmonale). The vascular remodeling creates extensive dead-space ventilation, severely reducing cardiac output and causing profound systemic tissue hypoxia despite potentially normal alveolar ventilation.",
        "solutions": [
            "Administer inhaled pulmonary vasodilators (e.g., Inhaled Nitric Oxide or Epoprostenol) to selectively dilate ventilated pulmonary beds.",
            "Strictly avoid any degree of hypoxia or hypercapnia, as both are potent triggers for further reactive pulmonary vasoconstriction.",
            "Optimize right ventricular preload; avoid both severe volume depletion and aggressive volume overload which could bow the intraventricular septum.",
            "Utilize inotropic support (e.g., Dobutamine or Milrinone) to assist right ventricular contractility if cardiac output falls.",
            "Minimize high PEEP and plateau pressures, as excessive intrathoracic pressure directly compresses pulmonary capillaries and worsens RV afterload.",
            "Treat underlying triggers, correct acid-base disturbances, and ensure the patient is heavily sedated to minimize oxygen consumption if mechanically ventilated."
        ]
    },
    "co_poison": {
        "condition": "Carbon Monoxide Toxicity",
        "description": "The metrics reflect critical carbon monoxide (CO) poisoning. CO binds to hemoglobin with an affinity >200 times that of oxygen, forming carboxyhemoglobin. This physically displaces oxygen and aggressively shifts the oxyhemoglobin dissociation curve to the left, preventing oxygen offloading at the tissue level. The result is catastrophic cellular hypoxia, lactic acidosis, and neurological damage, paradoxically coexisting with a falsely reassuring 'normal' standard pulse oximetry (SpO2) reading.",
        "solutions": [
            "Immediately apply 100% supplemental FiO2 via a non-rebreather mask or endotracheal tube to drastically reduce the half-life of carboxyhemoglobin.",
            "Obtain an arterial blood gas with co-oximetry to accurately measure the true functional oxygen saturation and carboxyhemoglobin fraction.",
            "Arrange for emergent transfer to a facility with a hyperbaric oxygen (HBO) chamber, especially if the patient shows neurological deficits or cardiac ischemia.",
            "Monitor serum lactate and cardiac enzymes, as profound tissue hypoxia readily precipitates myocardial injury.",
            "Ignore standard pulse oximetry (SpO2) readings, as standard two-wavelength devices cannot distinguish between oxyhemoglobin and carboxyhemoglobin.",
            "Provide supportive care for secondary complications such as seizures, arrhythmias, or anoxic brain injury."
        ]
    },
    "ards_mod": {
        "condition": "Moderate ARDS",
        "description": "The profile is consistent with moderate Acute Respiratory Distress Syndrome (ARDS). A robust inflammatory response has resulted in significant protein-rich fluid leak into the alveoli, causing widespread micro-atelectasis. The PaO2/FiO2 ratio has fallen between 100 and 200. Lung compliance is substantially reduced, and gas exchange is severely compromised by a rising right-to-left intrapulmonary shunt, demanding aggressive ventilator management to prevent hypoxemic failure.",
        "solutions": [
            "Strictly enforce ARDSNet low-tidal volume ventilation (4-6 mL/kg PBW) to mitigate sheer stress and volutrauma.",
            "Maintain plateau pressures below 30 cmH2O, accepting permissive hypercapnia if necessary to protect the fragile lung parenchyma.",
            "Utilize a higher PEEP strategy to maintain open alveoli throughout the entire respiratory cycle, reducing cyclical atelectrauma.",
            "Implement prone positioning early if the PaO2/FiO2 ratio consistently drops toward 150 despite optimized PEEP.",
            "Consider a short course of neuromuscular blockade if the patient exhibits severe patient-ventilator dyssynchrony.",
            "Employ a conservative fluid strategy to achieve a negative fluid balance and reduce the hydrostatic component of the alveolar edema."
        ]
    }
}

class RespiratoryEngine:
    @staticmethod
    def safe_float(val, default):
        try:
            if val is None or str(val).strip() == '': return float(default)
            return float(val)
        except ValueError:
            return float(default)

    @classmethod
    def calculate_simulation(cls, inputs, preset_id="", custom_desc="", custom_cond="", custom_plan_str=""):
        vt = max(10.0, inputs['vt_input'])
        peep = max(0.0, inputs['peep'])
        pplat = max(peep + 1.0, inputs['pplat'])
        pip = max(pplat + 1.0, inputs['pip'])
        flow_lmin = max(5.0, inputs['peak_flow'])
        peco2 = max(0.1, inputs['peco2'])
        cao2 = max(0.1, inputs['cao2'])
        cco2 = max(cao2 + 0.1, inputs['cco2'])
        cvo2 = min(cao2 - 0.1, inputs['cvo2'])
        hco3_input = max(0.1, inputs['hco3_input'])
        rr = max(1.0, inputs['rr'])
        ie = max(0.1, inputs['ie_ratio'])
        vco2 = max(10.0, inputs['vco2'])
        fio2_val = inputs['fio2']

        driving_pressure = pplat - peep
        compliance = vt / driving_pressure
        flow_lsec = flow_lmin / 60.0
        resistance = (pip - pplat) / flow_lsec
        min_vent_est = (vt * rr) / 1000.0
        
        vd_base = 0.35
        if compliance < 45: vd_base += (45.0 - compliance) * 0.012
        if resistance > 12: vd_base += (resistance - 12.0) * 0.008
        vd_vt_ratio = max(0.15, min(0.75, vd_base))
        
        alv_vent = max(0.5, min_vent_est * (1.0 - vd_vt_ratio))
        paco2 = round((0.863 * vco2) / alv_vent, 1)

        shunt_denominator = max(0.1, cco2 - cvo2)
        shunt_ratio = (cco2 - cao2) / shunt_denominator
        shunt_pct = round(max(0.01, min(0.95, shunt_ratio)) * 100, 1)
        
        try: ph = round(6.1 + math.log10(hco3_input / (0.0301 * paco2)), 2)
        except Exception: ph = 7.40

        try:
            custom_plan = json.loads(custom_plan_str) if custom_plan_str else []
        except Exception:
            custom_plan = []

        if preset_id == "custom" and (custom_desc or custom_cond):
            ai_result = {
                'condition': custom_cond if custom_cond else "Undifferentiated Pathophysiology",
                'description': custom_desc if custom_desc else "Custom physiological parameters detected requiring clinical correlation.",
                'solutions': custom_plan if custom_plan else ["Monitor vital signs strictly.", "Adjust ventilatory support based on ABG.", "Investigate underlying etiology."]
            }
        elif preset_id in DISEASE_PROFILES:
            ai_result = DISEASE_PROFILES[preset_id].copy()
            if custom_desc: ai_result['description'] = custom_desc
        else:
            ai_result = cls._fallback_ai_diagnostics(compliance, resistance, shunt_pct, vd_vt_ratio).copy()
            if custom_desc: ai_result['description'] = custom_desc

        acid_base_status = cls._analyze_acid_base(ph, paco2, hco3_input, preset_id if preset_id in DISEASE_PROFILES else "custom")
        p_A_O2 = round(((760 - 47) * (fio2_val / 100.0)) - (paco2 / 0.8), 1)
        pao2 = round(max(30, p_A_O2 - (shunt_pct * 1.2)), 1)
        t_cycle = 60.0 / rr
        tau = max(0.001, (resistance / 1000.0) * compliance)
        waveform_data = cls._generate_waveforms(t_cycle, ie, pip, peep, vt, tau)

        return {
            'compliance': round(compliance, 1), 'resistance': round(resistance, 1),
            'vd_vt': round(vd_vt_ratio * 100, 1), 'shunt': shunt_pct,
            'preset_id': preset_id if preset_id in DISEASE_PROFILES else "custom",
            'ai_condition': ai_result['condition'], 'ai_description': ai_result['description'], 
            'ai_solutions': ai_result['solutions'],
            'paco2': paco2, 'pao2': pao2, 'ph': ph, 'hco3': hco3_input, 
            'acid_base_status': acid_base_status, 'minute_vent': round(min_vent_est, 2),
            'waveform_data': json.dumps(waveform_data)
        }

    @staticmethod
    def _fallback_ai_diagnostics(compliance, resistance, shunt_pct, vd_vt_ratio):
        if compliance < 30 and shunt_pct > 25: return DISEASE_PROFILES['ards']
        elif resistance > 20: return DISEASE_PROFILES['asthma']
        elif vd_vt_ratio > 0.50: return DISEASE_PROFILES['pe']
        elif compliance > 50 and resistance > 12: return DISEASE_PROFILES['copd']
        elif compliance < 35 and shunt_pct < 15: return DISEASE_PROFILES['fibrosis']
        else: return DISEASE_PROFILES['healthy']

    @staticmethod
    def _analyze_acid_base(ph, paco2, hco3, preset_id):
        status = "Normal Acid-Base Equilibrium"
        if ph < 7.35:
            if paco2 > 45: status = "Partially Compensated Resp. Acidosis" if hco3 > 26 else "Acute Respiratory Acidosis"
            elif hco3 < 22: status = "Partially Compensated Met. Acidosis" if paco2 < 35 else "Acute Metabolic Acidosis"
            else: status = "Mixed Acidosis"
        elif ph > 7.45:
            if paco2 < 35: status = "Partially Compensated Resp. Alkalosis" if hco3 < 22 else "Acute Respiratory Alkalosis"
            elif hco3 > 26: status = "Partially Compensated Met. Alkalosis" if paco2 > 45 else "Acute Metabolic Alkalosis"
            else: status = "Mixed Alkalosis"
        else:
            if paco2 > 45 and hco3 > 26: status = "Fully Compensated Resp. Acidosis"
            elif paco2 < 35 and hco3 < 22: status = "Fully Compensated Resp. Alkalosis"

        pathology_contexts = {
            "healthy": "Homeostatic Baseline", "ards": "Severe Intrapulmonary Shunting", "copd": "Chronic CO2 Retainer Profile",
            "asthma": "Acute Bronchospastic Crisis", "fibrosis": "Restrictive Gas Exchange Impairment", "pe": "Acute Dead-Space Anomaly",
            "pneumonia": "Lobar Consolidation Defect", "neuro": "Neuromuscular Hypoventilation", "obesity": "Chest Wall Adiposity / Hypoventilation",
            "pneumothorax": "Acute Pleural Space Impairment", "edema": "Alveolar Flooding / Transudation", "cf": "Obstructive & Suppurative Defect",
            "kypho": "Structural Restrictive Hypoventilation", "bronch": "Chronic Dilated Airway Resistance", "mild_ards": "Early Phase Hyperventilation",
            "atelectasis": "Acute Alveolar Collapse", "flail": "Paradoxical Wall Motion / Contusion", "p_htn": "Pulmonary Vascular Resistance Impairment",
            "co_poison": "Cellular Hypoxia (PaO2 Dissociation)", "ards_mod": "Moderate Alveolar-Capillary Shunting", "custom": "Dynamic Patient Pathology"
        }
        context = pathology_contexts.get(preset_id, pathology_contexts.get("custom"))
        return f"{status} | {context}"

    @staticmethod
    def _generate_waveforms(t_cycle, ie, pip, peep, vt, tau):
        t_i = t_cycle * (1 / (1 + ie))
        t_pts, p_pts, v_pts, f_pts = [], [], [], []
        res = 40
        for i in range(res + 1):
            t = (i / res) * t_cycle
            t_pts.append(round(t, 3))
            if t <= t_i:
                p_pts.append(round(pip, 1))
                v_pts.append(round(vt * (1 - math.exp(-t / tau)), 1))
                f_pts.append(round(((vt / tau) * math.exp(-t / tau)), 1) * 0.06)
            else:
                t_exp = t - t_i
                p_pts.append(round(peep, 1))
                v_pts.append(round(vt * math.exp(-t_exp / tau), 1))
                f_pts.append(round(-((vt / tau) * math.exp(-t_exp / tau)), 1) * 0.06)
        return {'t': t_pts, 'p': p_pts, 'v': v_pts, 'f': f_pts}

# ==========================================
# 3. ADVANCED NEXT-LEVEL HTML, CSS & JAVASCRIPT
# ==========================================

BACKGROUND_SVG = ""

GLOBAL_CSS_JS = """
<script src="https://cdn.tailwindcss.com"></script>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;800&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
<style>
    body { font-family: 'Outfit', sans-serif; background-color: #020617; color: #f8fafc; overflow-x: hidden; min-height: 100vh; display: flex; flex-direction: column; }
    .font-mono { font-family: 'JetBrains Mono', monospace; }
    @keyframes holographicBreathe { 0% { transform: translate(-50%, -50%) scale(0.97); opacity: 0.15; } 50% { transform: translate(-50%, -50%) scale(1.04); opacity: 0.45; } 100% { transform: translate(-50%, -50%) scale(0.97); opacity: 0.15; } }
    .living-lung { position: fixed; top: 50%; left: 50%; width: 100vw; max-width: 900px; z-index: 0; pointer-events: none; animation: holographicBreathe 6s ease-in-out infinite; }
    .glass-panel { background: rgba(15, 23, 42, 0.78); backdrop-filter: blur(25px); border: 1px solid rgba(255, 255, 255, 0.12); position: relative; z-index: 10; box-shadow: 0 20px 40px rgba(0,0,0,0.6); }
    .glass-input { background: rgba(0, 0, 0, 0.7); border: 1px solid rgba(255, 255, 255, 0.15); color: #fff; transition: all 0.3s ease; }
    .glass-input:focus { outline: none; border-color: #22d3ee; box-shadow: 0 0 15px rgba(34,211,238,0.4); }
    ::-webkit-scrollbar { width: 6px; } ::-webkit-scrollbar-thumb { background: #334155; border-radius: 10px; }
    .glow-cyan { box-shadow: 0 0 20px rgba(34, 211, 238, 0.25); }
    .workspace-tab { transition: all 0.2s ease-in-out; }
    .workspace-tab.active { background: rgba(34, 211, 238, 0.15); border-color: #22d3ee; color: #22d3ee; }
    @keyframes pulseAlert { 0% { opacity: 1; border-color: rgba(244,63,94,0.8); } 50% { opacity: 0.4; border-color: rgba(244,63,94,0.2); } 100% { opacity: 1; border-color: rgba(244,63,94,0.8); } }
    .siri-orb { width:96px;height:96px;border-radius:999px;position:relative;background:radial-gradient(circle at 35% 30%,#f8fbff 0%,#b9eaff 16%,#6d5dfc 42%,#7c3aed 67%,#090b1a 100%);box-shadow:0 0 0 1px rgba(255,255,255,.16),0 0 45px rgba(99,102,241,.55),inset 0 0 30px rgba(255,255,255,.18);transition:transform .35s,box-shadow .35s;overflow:hidden}
    .siri-orb:before,.siri-orb:after{content:"";position:absolute;inset:14px;border-radius:50%;border:1px solid rgba(255,255,255,.18);animation:siriSpin 7s linear infinite}
    .siri-orb:after{inset:24px;border-color:rgba(103,232,249,.35);animation-duration:4s;animation-direction:reverse}
    .siri-orb.listening{transform:scale(1.08);box-shadow:0 0 0 1px rgba(255,255,255,.18),0 0 70px rgba(56,189,248,.7),0 0 120px rgba(124,58,237,.38)}
    @keyframes siriSpin{to{transform:rotate(360deg)}}
    .siri-overlay{background:radial-gradient(circle at 50% 35%,rgba(79,70,229,.18),transparent 42%),rgba(2,6,23,.78);backdrop-filter:blur(24px)}
    .metric-orbit{animation: orbitPulse 3.2s ease-in-out infinite}
    @keyframes orbitPulse{0%,100%{transform:translateY(0);opacity:.9}50%{transform:translateY(-3px);opacity:1}}
    .nx3-cinema body{background:#000b12}
</style>
<script>
    function updateClock() {
        const d = new Date();
        const lang = localStorage.getItem('selectedLang') || 'en-US';
        const timeStr = d.toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        const dayStr = d.toLocaleDateString(lang, { weekday: 'long' });
        const dateStr = d.toLocaleDateString(lang, { year: 'numeric', month: 'long', day: 'numeric' });
        
        const clockTimeEl = document.getElementById('clock-time');
        if(clockTimeEl) {
            clockTimeEl.innerText = timeStr;
            document.getElementById('clock-day').innerText = dayStr;
            document.getElementById('clock-date').innerText = dateStr;
        }
    }
    setInterval(updateClock, 1000);
    window.onload = function() {
        updateClock();
        checkVentilatorAlarms();
    };

    function switchWorkspaceTab(tabId) {
        document.querySelectorAll('.workspace-section').forEach(el => el.classList.add('hidden'));
        document.querySelectorAll('.workspace-tab').forEach(el => el.classList.remove('active'));
        document.getElementById('section-' + tabId).classList.remove('hidden');
        document.getElementById('tab-' + tabId).classList.add('active');
    }

    function checkVentilatorAlarms() {
        const pplatEl = document.getElementById('val-pplat');
        const pao2El = document.getElementById('val-pao2');
        const alarmContainer = document.getElementById('alarm-banner');
        
        if(!pplatEl || !alarmContainer) return;
        
        let pplatVal = parseFloat(pplatEl.innerText) || 15;
        let pao2Val = parseFloat(pao2El?.innerText) || 90;
        
        let alarms = [];
        if (pplatVal > 30) alarms.push("HIGH PRESSURE ALARM: Plateau pressure exceeds 30 cmH2O (Barotrauma risk).");
        if (pao2Val < 60) alarms.push("HYPOXEMIA ALARM: PaO2 is critically depressed (<60 mmHg).");
        
        if (alarms.length > 0) {
            alarmContainer.innerHTML = alarms.map(a => `<div class="bg-rose-950/80 border border-rose-500/50 text-rose-300 px-4 py-2 rounded-xl text-xs font-mono uppercase font-bold flex items-center justify-between mb-2"><span>⚠️ ${a}</span><span class="animate-ping h-2 w-2 rounded-full bg-rose-500"></span></div>`).join('');
            alarmContainer.classList.remove('hidden');
        } else {
            alarmContainer.classList.add('hidden');
            alarmContainer.innerHTML = '';
        }
    }

    const TRANSLATIONS = {
        en: {
            brand: "AERO<span class='text-cyan-400'>LUNG</span>",
            settings: "Settings", logout: "Logout", db_title: "Respiratory model",
            select_preset: "-- Select Pathology --", override: "Simulation parameters",
            btn_scan: "Analyze educational notes", standby_title: "System Standby", standby_desc: "Select pathology, scan patient record, or activate Lyra.",
            primary_diag: "Simulated condition", physio: "Physiology", action_plan: "Action Plan",
            abg: "Arterial Blood Gas", mech_exp: "Mechanics Explained",
            comp: "Compliance", res: "Resistance", dead: "Dead Space", shunt: "Shunt",
            graphs: "Waveform Analytics", lyra_btn: "Wake Lyra", lyra_status: "Lyra Sleeping", copy_btn: "Copy Config",
            tab_dashboard: "Live Workspace", tab_analytics: "Advanced Telemetry", tab_protocols: "Clinical Protocols",
            
            "healthy_cond": "Stable Pulmonary Homeostasis", "healthy_desc": "Ventilatory mechanics, airway resistance, and gas exchange are within normal limits.",
            "ards_cond": "Severe Acute Respiratory Distress Syndrome", "ards_desc": "Profound hypoxemia secondary to intrapulmonary shunting and stiff non-compliant lungs.",
            "copd_cond": "End-Stage COPD / Emphysema", "copd_desc": "High static compliance with elevated airway resistance and loss of elastic recoil.",
            "asthma_cond": "Status Asthmaticus", "asthma_desc": "Critically elevated airway resistance indicating severe bronchospasm and mucus plugging.",
            "fibrosis_cond": "Advanced Pulmonary Fibrosis", "fibrosis_desc": "Restricted lung volumes due to dense parenchymal scarring. Compliance is critically low.",
            "pe_cond": "Massive Pulmonary Embolism", "pe_desc": "Severe dead-space (Vd/Vt) anomaly. Alveoli are ventilated, but blood flow is obstructed.",
            "pneumonia_cond": "Severe Lobar Pneumonia", "pneumonia_desc": "Localized alveolar filling causing significant right-to-left intrapulmonary shunting.",
            "neuro_cond": "Neuromuscular Pump Failure", "neuro_desc": "Lung mechanics are normal, but minute ventilation is grossly inadequate leading to hypercapnia.",
            "obesity_cond": "Obesity Hypoventilation Syndrome", "obesity_desc": "Decreased compliance due to adiposity on the chest wall, leading to CO2 retention.",
            "pneumothorax_cond": "Tension Pneumothorax", "pneumothorax_desc": "Catastrophic loss of compliance combined with acute hypercapnia and mediastinal shift.",
            "edema_cond": "Cardiogenic Pulmonary Edema", "edema_desc": "Reduced compliance and elevated shunt indicative of fluid transudation from LV failure.",
            "cf_cond": "Cystic Fibrosis Exacerbation", "cf_desc": "Mixed obstructive/shunting defect. Purulent secretions causing high resistance.",
            "kypho_cond": "Severe Kyphoscoliosis Decompensation", "kypho_desc": "Structural chest wall deformity restricting lung expansion, leading to hypercapnia.",
            "bronch_cond": "Acute Bronchiectasis Exacerbation", "bronch_desc": "Chronically dilated, scarred airways filled with sputum causing massive resistance.",
            "mild_ards_cond": "Early / Mild ARDS", "mild_ards_desc": "Decreasing compliance and tachypnea causing respiratory alkalosis early in disease process.",
            "atelectasis_cond": "Major Lobar Atelectasis", "atelectasis_desc": "Acute loss of lung volume due to collapsed lobe, resulting in decreased compliance.",
            "flail_cond": "Flail Chest / Blunt Thoracic Trauma", "flail_desc": "Paradoxical chest wall movement due to rib fractures, leading to impaired compliance.",
            "p_htn_cond": "Pulmonary Hypertension / Cor Pulmonale", "p_htn_desc": "Right-sided heart failure causing poor perfusion. High dead space and stiff vasculature.",
            "co_poison_cond": "Carbon Monoxide Toxicity", "co_poison_desc": "Critical cellular hypoxia despite standard SpO2 indicating excellent oxygenation.",
            "ards_mod_cond": "Moderate ARDS", "ards_mod_desc": "Significant intrapulmonary shunting. PaO2/FiO2 ratio below 200."
        },
        es: {
            brand: "AERO<span class='text-cyan-400'>LUNG</span>",
            settings: "Ajustes", logout: "Salir", db_title: "Matriz de Patología",
            select_preset: "-- Seleccionar Patología --", override: "Anulación Manual",
            btn_scan: "Sincronizar Datos", standby_title: "Sistema en Espera", standby_desc: "Seleccione patología, escanee registro o active Lyra.",
            primary_diag: "Diagnóstico Principal", physio: "Fisiología", action_plan: "Plan de Acción",
            abg: "Gases Arteriales", mech_exp: "Mecánica Explicada",
            comp: "Distensibilidad", res: "Resistencia", dead: "Espacio Muerto", shunt: "Cortocircuito",
            graphs: "Análisis de Ondas", lyra_btn: "Despertar Lyra", lyra_status: "Lyra Durmiendo", copy_btn: "Copiar Config",
            tab_dashboard: "Espacio de Trabajo", tab_analytics: "Telemetría Avanzada", tab_protocols: "Protocolos Clínicos",
            
            "healthy_cond": "Homeostasis Pulmonar Estable", "healthy_desc": "La mecánica ventilatoria, la resistencia de las vías respiratorias y el intercambio de gases están dentro de los límites normales.",
            "ards_cond": "Síndrome de Dificultad Respiratoria Aguda Severa", "ards_desc": "Hipoxemia profunda secundaria a un cortocircuito intrapulmonar y pulmones rígidos no distensibles.",
            "copd_cond": "EPOC en Etapa Terminal / Enfisema", "copd_desc": "Distensibilidad estática alta con resistencia elevada de las vías respiratorias y pérdida de retroceso elástico.",
            "asthma_cond": "Estado Asmático", "asthma_desc": "Resistencia de las vías respiratorias críticamente elevada que indica broncoespasmo severo y tapones de moco.",
            "fibrosis_cond": "Fibrosis Pulmonar Avanzada", "fibrosis_desc": "Volúmenes pulmonares restringidos debido a cicatrices parenchymatosas densas. La distensibilidad es críticamente baja.",
            "pe_cond": "Embolia Pulmonar Masiva", "pe_desc": "Anomalía severa del espacio muerto (Vd/Vt). Los alvéolos están ventilados, pero el flujo sanguíneo está obstruido.",
            "pneumonia_cond": "Neumonía Lobar Severa", "pneumonia_desc": "Llenado alveolar localizado que causa un cortocircuito intrapulmonar significativo de derecha a izquierda.",
            "neuro_cond": "Fallo de la Bomba Neuromuscular", "neuro_desc": "La mecánica pulmonar es normal, pero la ventilación minuto es sumamente inadeada, lo que lleva a la hipercapnia.",
            "obesity_cond": "Síndrome de Hipoventilación por Obesidad", "obesity_desc": "Disminución de la distensibilidad debido a la adiposidad en la pared torácica, lo que lleva a la retención de CO2.",
            "pneumothorax_cond": "Neumotórax a Tensión", "pneumothorax_desc": "Pérdida catastrófica de distensibilidad combinada con hipercapnia aguda y desplazamiento mediastínico.",
            "edema_cond": "Edema Pulmonar Cardiogénico", "edema_desc": "Reducción de la distensibilidad y cortocircuito elevado indicativo de trasudación de líquidos por insuficiencia del VI.",
            "cf_cond": "Exacerbación de Fibrosis Quística", "cf_desc": "Defecto mixto obstructivo / de cortocircuito. Secreciones purulentas que causan alta resistencia.",
            "kypho_cond": "Descompensación Severa de Cifoescoliosis", "kypho_desc": "Deformidad estructural de la pared torácica que restringe la expansión pulmonar, lo que lleva a la hipercapnia.",
            "bronch_cond": "Exacerbación de Bronquiectasia Aguda", "bronch_desc": "Vías respiratorias crónicamente dilatadas y cicatrizadas llenas de esputo que causan una resistencia masiva.",
            "mild_ards_cond": "SDRA Temprano / Leve", "mild_ards_desc": "Disminución de la distensibilidad y taquipnea que causan alcalosis respiratoria en las primeras etapas de la enfermedad.",
            "atelectasis_cond": "Atelectasis Lobar Mayor", "atelectasis_desc": "Pérdida aguda de volumen pulmonar debido al lóbulo colapsado, lo que resulta en una disminución de la distensibilidad.",
            "flail_cond": "Tórax Inestable / Trauma Torácico Cerrado", "flail_desc": "Movimiento paradójico de la pared torácica debido a fracturas de costillas, lo que lleva a una distensibilidad alterada.",
            "p_htn_cond": "Hipertensión Pulmonaire / Cor Pulmonale", "p_htn_desc": "Insuficiencia cardíaca derecha que causa mala perfusión. Espacio muerto alto y vasculatura rígida.",
            "co_poison_cond": "Toxicidad por Monóxido de Carbono", "co_poison_desc": "Hipoxia celular crítica a pesar de que el SpO2 estándar indica una oxigenación excelente.",
            "ards_mod_cond": "SDRA Moderado", "ards_mod_desc": "Cortocircuito intrapulmonar significativo. Relación PaO2/FiO2 por debajo de 200."
        },
        fr: {
            brand: "AERO<span class='text-cyan-400'>LUNG</span>",
            settings: "Paramètres", logout: "Quitter", db_title: "Matrice Pathologique",
            select_preset: "-- Choisir Pathologie --", override: "Contrôle Manuel",
            btn_scan: "Synchroniser", standby_title: "En Veille", standby_desc: "Sélectionnez, analysez un dossier, ou activez Lyra.",
            primary_diag: "Diagnostic Principal", physio: "Physiologie", action_plan: "Plan d'Action",
            abg: "Gaz du Sang", mech_exp: "Mécanique Expliquée",
            comp: "Compliance", res: "Résistance", dead: "Espace Mort", shunt: "Shunt",
            graphs: "Analyse des Ondes", lyra_btn: "Réveiller Lyra", lyra_status: "Lyra Dort", copy_btn: "Copier Config",
            tab_dashboard: "Espace de Travail", tab_analytics: "Télémétrie Avancée", tab_protocols: "Protocoles Cliniques",
            
            "healthy_cond": "Homéostasie Pulmonaire Stable", "healthy_desc": "La mécanique ventilatoire, la résistance et les échanges gazeux sont normaux.",
            "ards_cond": "Syndrome de Détresse Respiratoire Aiguë Sévère", "ards_desc": "Hypoxémie profonde secondaire à un shunt intrapulmonaire et des poumons rigides.",
            "copd_cond": "BPCO au Stade Terminal / Emphysème", "copd_desc": "Compliance statique élevée avec résistance des voies aériennes élevée et perte de recul élastique.",
            "asthma_cond": "État de Mal Asthmatique", "asthma_desc": "Résistance extrêmement élevée indiquant un bronchospasme sévère et des bouchons muqueux.",
            "fibrosis_cond": "Fibrose Pulmonaire Avancée", "fibrosis_desc": "Volumes pulmonaires restreints dus à de denses cicatrices parenchymateuses. La compliance est très faible.",
            "pe_cond": "Embolie Pulmonaire Massive", "pe_desc": "Anomalie sévère de l'espace mort (Vd/Vt). Les alvéoles sont ventilées, mais le flux sanguin est obstrué.",
            "pneumonia_cond": "Pneumonie Lobaire Sévère", "pneumonia_desc": "Remplissage alvéolaire localisé provoquant un important shunt intrapulmonaire droite-gauche.",
            "neuro_cond": "Défaillance de la Pompe Neuromusculaire", "neuro_desc": "Mécanique pulmonaire normale, mais ventilation minute inadéquate entraînant une hypercapnie.",
            "obesity_cond": "Syndrome d'Hypoventilation de l'Obésité", "obesity_desc": "Diminution de la compliance due à l'adiposité de la paroi thoracique, entraînant une rétention de CO2.",
            "pneumothorax_cond": "Pneumothorax sous Tension", "pneumothorax_desc": "Perte catastrophique de compliance combinée à une hypercapnie aiguë et un déplacement médiastinal.",
            "edema_cond": "Œdème Pulmonaire Cardiogénique", "edema_desc": "Compliance réduite et shunt élevé indiquant une transsudation de liquide due à une insuffisance ventriculaire gauche.",
            "cf_cond": "Exacerbation de la Mucoviscidose", "cf_desc": "Défaut mixte obstructif/shunt. Sécrétions purulentes provoquant une forte résistance.",
            "kypho_cond": "Décompensation Sévère de Cyphoscoliose", "kypho_desc": "Déformation structurelle de la paroi thoracique limitant l'expansion pulmonaire.",
            "bronch_cond": "Exacerbation Aiguë de Bronchectasie", "bronch_desc": "Voies respiratoires chroniquement dilatées et cicatrisées remplies d'expectorations.",
            "mild_ards_cond": "SDRA Précoce / Léger", "mild_ards_desc": "Diminution de la compliance et tachypnée provoquant une alcalose respiratoire au début de la maladie.",
            "atelectasis_cond": "Atélectasie Lobaire Majeure", "atelectasis_desc": "Perte aiguë de volume pulmonaire due à l'effondrement du lobe, entraînant une diminution de la compliance.",
            "flail_cond": "Volet Costal / Traumatisme Thoracique Fermé", "flail_desc": "Mouvement paradoxal de la paroi thoracique dû à des fractures des côtes, entraînant une altération de la compliance.",
            "p_htn_cond": "Hypertension Pulmonaire / Cœur Pulmonaire", "p_htn_desc": "Insuffisance cardiaque droite entraînant une mauvaise perfusion. Espace mort élevé et vaisseaux rigides.",
            "co_poison_cond": "Intoxication au Monoxyde de Carbone", "co_poison_desc": "Hypoxie cellulaire critique malgré une SpO2 standard indiquant une excellente oxygénation.",
            "ards_mod_cond": "SDRA Modéré", "ards_mod_desc": "Shunt intrapulmonaire important. Rapport PaO2/FiO2 inférieur à 200."
        }
    };

    function changeLanguage(lang) {
        localStorage.setItem('selectedLang', lang);
        document.querySelectorAll('[data-i18n]').forEach(el => {
            const key = el.getAttribute('data-i18n');
            if (TRANSLATIONS[lang] && TRANSLATIONS[lang][key]) el.innerHTML = TRANSLATIONS[lang][key];
        });
        
        const presetId = document.getElementById('current_preset_id')?.value;
        if(presetId && presetId !== 'custom') {
            const condEl = document.getElementById('ai-cond');
            const descEl = document.getElementById('ai-desc');
            const customVal = document.getElementById('custom_ai_desc')?.value;
            
            if (condEl && TRANSLATIONS[lang][presetId + '_cond']) condEl.innerText = TRANSLATIONS[lang][presetId + '_cond'];
            
            if (descEl) {
                if (customVal && customVal.trim() !== '') {
                    descEl.innerText = customVal;
                } else if (TRANSLATIONS[lang][presetId + '_desc']) {
                    descEl.innerText = TRANSLATIONS[lang][presetId + '_desc'];
                }
            }
        }

        const dd = document.getElementById('preset-dropdown');
        if(dd) dd.options[0].text = TRANSLATIONS[lang]['select_preset'];
    }

    function copyConfiguration() {
        const dd = document.getElementById('preset-dropdown');
        const pathName = dd.options[dd.selectedIndex].text;
        const configText = `--- AEROLUNG SYNC EXPORT ---\nPathology: ${pathName}\nVt: ${document.getElementById('vt_input').value} mL\nRate: ${document.getElementById('rr').value} bpm\nPIP: ${document.getElementById('pip').value} cmH2O\nPplat: ${document.getElementById('pplat').value} cmH2O\nPEEP: ${document.getElementById('peep').value} cmH2O\nFiO2: ${document.getElementById('fio2').value} %\n-----------------------------`;
        navigator.clipboard.writeText(configText).then(() => {
            const btn = document.getElementById('copy-btn');
            const originalText = btn.innerText;
            btn.innerText = "Copied!";
            btn.classList.add('bg-emerald-600');
            setTimeout(() => { btn.innerText = originalText; btn.classList.remove('bg-emerald-600'); }, 2000);
        });
    }

    function processClinicalNotes() {
        const text = document.getElementById('patient_record_input').value.toLowerCase();
        if(!text.trim()) return;
        
        document.getElementById('notes-modal').classList.add('hidden');
        
        let suspicion = 'Undifferentiated Respiratory Distress';
        let evidence = "The patient presents with respiratory compromise of mixed or atypical etiology. No single classic pattern dominated the narrative. Clinical presentation warrants broad diagnostic workup.";
        let missing = "Comprehensive metabolic panel, ABG, and advanced imaging (CT Chest).";
        let treatments = ["Ensure airway patency and adequate oxygenation.", "Obtain stat ABG and portable chest X-ray.", "Initiate continuous hemodynamic and SpO2 monitoring.", "Prepare for potential escalation of support."];
        let presetMap = 'custom';

        let vitals = [];
        const hrMatch = text.match(/(?:hr|heart rate|pulse|tachycardia).*?(\d{2,3})/);
        if (hrMatch) vitals.push(`Heart Rate: ${hrMatch[1]} bpm`);
        const rrMatch = text.match(/(?:rr|respiratory rate|breaths).*?(\d{2,3})/);
        if (rrMatch) vitals.push(`Respiratory Rate: ${rrMatch[1]} bpm`);
        const spo2Match = text.match(/(?:spo2|saturation|sat).*?(\d{2,3})/);
        if (spo2Match) vitals.push(`SpO2: ${spo2Match[1]}%`);
        let vitalsStr = vitals.length > 0 ? `\n\nEXTRACTED VITALS: ${vitals.join(' | ')}. These parameters indicate physiological stress correlating with the suspected pathology.` : "";

        const pathologyProfiles = [
            {
                name: 'End-Stage COPD / Emphysema',
                keywords: ['smok', 'barrel', 'productive cough', 'hyperinflation', 'expiratory phase', 'coalesced bullae', 'gold guidelines', 'fev1'],
                evidence: "Chronic productive cough and heavy smoking history strongly suggest COPD with underlying emphysematous changes, chronic air trapping, and hyperinflation.",
                missing: "Formal Spirometry showing FEV1/FVC < 0.70 to confirm severe obstruction, and a current baseline ABG to check for chronic hypercapnia.",
                treatments: ["Administer continuous nebulized bronchodilators (Albuterol/Ipratropium).", "Initiate systemic IV corticosteroids.", "Target SpO2 of 88-92% to prevent blunting of hypoxic drive.", "Utilize NiPPV/BiPAP to reduce work of breathing."],
                presetMap: 'copd'
            },
            {
                name: 'Status Asthmaticus',
                keywords: ['wheez', 'asthma', 'albuterol', 'bronchospasm', 'fluticasone', 'montelukast', 'atopic', 'eosinophilic'],
                evidence: "Auscultation of loud, bilateral expiratory wheezing along with episodic shortness of breath suggests severe reactive airway disease and critical bronchospasm.",
                missing: "Peak expiratory flow rate (PEFR) and response to continuous nebulization.",
                treatments: ["Administer continuous nebulized Albuterol and Ipratropium.", "Immediate IV Corticosteroids (e.g., Solu-Medrol).", "Consider IV Magnesium Sulfate for severe refractory bronchospasm."],
                presetMap: 'asthma'
            },
            {
                name: 'Cardiogenic Pulmonary Edema',
                keywords: ['orthopnea', 'frothy', 'jvd', 'jugular vein', 'bnp', 'furosemide', 'chf', 'cardiomegaly', 'pcwp'],
                evidence: "Findings of bibasilar crackles, orthopnea, and hypoxemia strongly point to left ventricular failure causing massive fluid transudation into the alveoli.",
                missing: "Echocardiogram to assess left ventricular ejection fraction and a stat NT-proBNP level.",
                treatments: ["Administer IV loop diuretics (e.g., Furosemide) immediately.", "Apply CPAP or BiPAP to decrease work of breathing and displace alveolar fluid.", "Administer vasodilators (e.g., Nitroglycerin) to reduce cardiac preload."],
                presetMap: 'edema'
            },
            {
                name: 'Pneumothorax / Tension Pneumothorax',
                keywords: ['pneumothorax', 'collapsed lung', 'hyperresonance', 'absent breath', 'tracheal deviation', 'visceral pleura', 'deep sulcus sign'],
                evidence: "Asymmetric or completely absent breath sounds combined with hyperresonance to percussion indicates a critical air leak into the pleural space.",
                missing: "Immediate upright chest X-ray or point-of-care thoracic ultrasound (POCUS looking for absence of lung sliding).",
                treatments: ["Perform urgent needle decompression if tension physiology (hemodynamic collapse, tracheal deviation) is present.", "Prepare for formal tube thoracostomy insertion.", "Administer high-flow 100% oxygen to facilitate pleural gas reabsorption."]
            },
            {
                name: 'Acute Respiratory Distress Syndrome (ARDS)',
                keywords: ['ards', 'refractory hypoxemia', 'pao2/fio2', 'p/f ratio', 'non-cardiogenic', 'bilateral infiltrates', 'diffuse alveolar damage', 'berlin criteria'],
                evidence: "Severe hypoxemia highly refractory to standard high-flow oxygen delivery paired with bilateral pulmonary infiltrates strongly points to a diffuse alveolar capillary leak condition.",
                missing: "Calculation of the precise PaO2/FiO2 ratio and an echocardiogram to definitively rule out a primary hydrostatic cardiogenic origin.",
                treatments: ["Initiate low-tidal-volume lung-protective ventilation settings (4-6 mL/kg predicted body weight).", "Titrate high positive end-expiratory pressure (PEEP) tables to preserve recruitment.", "Enforce early prolonged prone positioning cycles (16+ hours per day) for severe cases."]
            }
        ];

        let leadingProfile = null;
        let highestScore = 0;

        pathologyProfiles.forEach(profile => {
            let currentScore = 0;
            profile.keywords.forEach(keyword => {
                if (text.includes(keyword)) { currentScore++; }
            });
            if (currentScore > highestScore) {
                highestScore = currentScore;
                leadingProfile = profile;
            }
        });

        if (leadingProfile && highestScore >= 2) {
            suspicion = leadingProfile.name;
            evidence = leadingProfile.evidence + vitalsStr;
            missing = leadingProfile.missing;
            treatments = leadingProfile.treatments;
            if (leadingProfile.presetMap) presetMap = leadingProfile.presetMap;
        } else {
            suspicion = 'Atypical Pulmonary Insufficiency';
            evidence = "The patient shows objective signs of respiratory stress, but the clinical clues do not isolate a classic preset or specific disease footprint. Requires open diagnostic mapping." + vitalsStr;
            missing = "High-Resolution CT Chest, Arterial Blood Gas profiling, and urgent specialist consultation.";
            treatments = ["Deliver supplemental oxygen to safeguard vital organs.", "Initiate continuous monitoring of cardiac rhythm and SpO2.", "Coordinate a formal pulmonology evaluation."];
        }

        const formattedOutput = `PRIMARY SUSPICION: ${suspicion.toUpperCase()}\n\nCLINICAL EVIDENCE: ${evidence}\n\nMISSING DATA: ${missing}`;
        
        document.getElementById('custom_ai_desc').value = formattedOutput;
        const condElem = document.getElementById('custom_ai_cond');
        if(condElem) condElem.value = suspicion;
        const planElem = document.getElementById('custom_ai_plan');
        if(planElem) planElem.value = JSON.stringify(treatments);
        
        const langCode = localStorage.getItem('selectedLang') || 'en';
        let msg = "Record analyzed. Generating profile for " + suspicion.toUpperCase();
        document.getElementById('lyra-status').innerText = msg;
        lyraSpeak(msg, langCode);
        
        if (presetMap !== 'custom') {
            setTimeout(() => { loadPreset(presetMap); }, 2500);
        } else {
            document.getElementById('preset_id').value = 'custom';
            document.getElementById('preset-dropdown').value = 'custom';
            setTimeout(() => { document.getElementById('calc-form').submit(); }, 2500);
        }
    }

    let recognition;
    let lyraActive = false;
    const LYRA = {active:false, voiceOut:true, mode:'SIRI', history:[], contexts:[], confidence:1, lastReply:'Ready when you are.'};
    const LYRA_COMMANDS = {healthy:'healthy',normal:'healthy',ards:'ards',copd:'copd',epoc:'copd',bpco:'copd',asthma:'asthma',fibrosis:'fibrosis',embolism:'pe',embolus:'pe','pulmonary embolism':'pe',pe:'pe',pneumonia:'pneumonia',neumonia:'pneumonia',edema:'edema',oedema:'edema',pneumothorax:'pneumothorax',bronchiectasis:'bronch','cystic fibrosis':'cf',obesity:'obesity',kyphoscoliosis:'kypho',atelectasis:'atelectasis','flail chest':'flail','pulmonary hypertension':'p_htn','carbon monoxide':'co_poison','moderate ards':'ards_mod','mild ards':'mild_ards'};
    function lyraSetStatus(msg,tone='normal'){
      const e=document.getElementById('lyra-status'); if(e)e.innerText=msg;
      const st=document.getElementById('lyra-state'); if(st){st.innerText=tone==='alert'?'ALERT':tone==='busy'?'BUSY':'READY';st.className='px-2 py-1 rounded-lg text-[9px] font-black uppercase tracking-widest '+(tone==='alert'?'bg-rose-400/10 border border-rose-400/20 text-rose-300':tone==='busy'?'bg-amber-400/10 border border-amber-400/20 text-amber-300':'bg-emerald-400/10 border border-emerald-400/20 text-emerald-300');}
    }
    function lyraSpeak(text,lang){if(!LYRA.voiceOut||!('speechSynthesis'in window))return;window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text);u.lang=lang==='es'?'es-ES':lang==='fr'?'fr-FR':'en-US';u.pitch=.94;u.rate=.98;window.speechSynthesis.speak(u)}
    function lyraLog(command,result,kind='info'){
      LYRA.history.unshift({time:new Date().toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'}),command,result,kind});LYRA.history=LYRA.history.slice(0,40);renderLyraHub();
    }
    function lyraToggleVoice(){LYRA.voiceOut=!LYRA.voiceOut;if(!LYRA.voiceOut&&'speechSynthesis'in window)window.speechSynthesis.cancel();const a=document.getElementById('lyra-voice-btn');if(a)a.innerText=LYRA.voiceOut?'Voice On':'Voice Off';renderLyraHub()}
    function openLyraHub(){document.getElementById('lyra-hub')?.classList.remove('hidden');renderLyraHub()}
    function closeLyraHub(){document.getElementById('lyra-hub')?.classList.add('hidden')}
    function renderLyraHub(){
      const h=document.getElementById('lyra-hub-history');if(h)h.innerHTML=LYRA.history.length?LYRA.history.slice(0,14).map(x=>`<div class="lyra-history-item"><div class="flex justify-between gap-2"><span class="text-violet-200 font-bold">${x.command}</span><span class="text-[9px] text-slate-500">${x.time}</span></div><div class="text-[10px] text-slate-400 mt-1">${x.result}</div></div>`).join(''):'<div class="text-xs text-slate-500">No commands yet.</div>';
      const c=document.getElementById('lyra-context');if(c)c.innerHTML=(LYRA.contexts.length?LYRA.contexts:['No active context']).map(x=>`<span class="px-2 py-1 rounded-lg bg-white/5 border border-white/10 text-[9px] text-slate-300">${x}</span>`).join('');
      const m=document.getElementById('lyra-mode');if(m)m.innerText=LYRA.mode;const cf=document.getElementById('lyra-confidence');if(cf)cf.innerText=Math.round(LYRA.confidence*100)+'%';const n=document.getElementById('lyra-command-count');if(n)n.innerText=LYRA.history.length;const hn=document.getElementById('lyra-hub-history-count');if(hn)hn.innerText=LYRA.history.length+' events';const hv=document.getElementById('lyra-hub-voice-state');if(hv)hv.innerText=LYRA.voiceOut?'ON':'OFF';
    }
    function lyraHelp(){const msg='Commands: load pathology; set PEEP, FiO2, RR, Pplat, VT or flow; show risk, telemetry or protocols; compare two presets; analyze a note; cinema; save note; stop.';lyraSetStatus(msg);lyraLog('help',msg);lyraSpeak(msg,localStorage.getItem('selectedLang')||'en')}
    function lyraMatchPathology(text){const keys=Object.keys(LYRA_COMMANDS).sort((a,b)=>b.length-a.length);const k=keys.find(k=>text.includes(k));return k?LYRA_COMMANDS[k]:null}
    function lyraMetric(text){const patterns=[['peep','peep'],['fio2','fio2'],['fi o2','fio2'],['pplat','pplat'],['plateau pressure','pplat'],['pip','pip'],['rr','rr'],['rate','rr'],['respiratory rate','rr'],['vt','vt_input'],['tidal volume','vt_input'],['flow','peak_flow'],['i:e','ie_ratio']];for(const [label,id] of patterns){const m=text.match(new RegExp(label.replace(':','')+'\\s*(?:to|=)?\\s*(\\d+(?:\\.\\d+)?)'));if(m)return{id,value:parseFloat(m[1]),label}}return null}
    function lyraCompare(text){const clean=text.replace(/^compare\s+/,'').replace(/\s+versus\s+/,'|').replace(/\s+vs\s+/,'|').replace(/\s+with\s+/,'|');const parts=clean.split('|').map(x=>x.trim()).filter(Boolean);if(parts.length<2){lyraSetStatus('Use: compare COPD vs ARDS','alert');return}const find=q=>Object.keys(PRESETS).find(k=>q.includes(k))||lyraMatchPathology(q);const a=find(parts[0]),b=find(parts[1]);if(!a||!b){lyraSetStatus('I could not identify both comparison presets.','alert');return}const A=PRESETS[a],B=PRESETS[b],rows=[['VT',A.vt,B.vt],['RR',A.rr,B.rr],['PIP',A.pip,B.pip],['Pplat',A.pplat,B.pplat],['PEEP',A.peep,B.peep],['FiO2',A.fio2,B.fio2],['I:E',A.ie,B.ie]];document.getElementById('lyra-compare-card')?.classList.remove('hidden');document.getElementById('lyra-compare-a').innerText=a.toUpperCase();document.getElementById('lyra-compare-b').innerText=b.toUpperCase();document.getElementById('lyra-compare-output').innerHTML=rows.map(r=>`<div class="grid grid-cols-3 gap-2 py-2 border-b border-white/5 text-[10px]"><span class="text-slate-400">${r[0]}</span><span class="text-cyan-300 font-mono">${r[1]}</span><span class="text-violet-300 font-mono">${r[2]}</span></div>`).join('');const msg=`Comparison ready: ${a} versus ${b}.`;lyraSetStatus(msg);lyraLog(`compare ${a} ${b}`,msg);lyraSpeak(msg,localStorage.getItem('selectedLang')||'en')}
    function lyraApplyMetric(id,value,label){const el=document.getElementById(id);if(!el){lyraSetStatus('That parameter is not available.','alert');return}el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));document.getElementById('preset_id').value='custom';lyraSetStatus(`${label.toUpperCase()} set to ${value}. Recomputing telemetry.`,'busy');lyraLog(`set ${label} ${value}`,`Applied ${label}=${value}`);document.getElementById('calc-form')?.requestSubmit()}
    function processLyraCommand(text,lang){
      const raw=(text||'').trim(),t=raw.toLowerCase();if(!t)return;LYRA.confidence=1;openLyraHub();if(t==='new case'||t.includes('surprise me')||t.includes('give me a case')){nexus3RandomCase();LYRA.lastReply='I picked a new learning case for you.';lyraSetStatus(LYRA.lastReply);lyraSpeak(LYRA.lastReply,lang);lyraLog(raw,LYRA.lastReply);return;}
      if(t==='help'||t.includes('what can you do')||t.includes('commands'))return lyraHelp();
      if(t.includes('voice off')){LYRA.voiceOut=false;lyraSetStatus('Voice output muted.');lyraLog(raw,'Voice output muted.');return}
      if(t.includes('voice on')){LYRA.voiceOut=true;lyraSetStatus('Voice output enabled.');lyraLog(raw,'Voice output enabled.');return}
      if(t.includes('analyze')||t.includes('clinical note')||t.includes('record')){document.getElementById('notes-modal')?.classList.remove('hidden');lyraSetStatus('Clinical Record Synchronizer opened.','busy');lyraLog(raw,'Record analyzer opened.');return}
      if(/^(open|show|launch) (the )?(mechanics|respiratory mechanics|waveform) lab$/.test(t)){window.aeroOpenMechanics();lyraSetStatus('Mechanics Lab opened.');lyraLog(raw,'Mechanics Lab opened.');return}
      if(t.includes('telemetry')||t.includes('waveform')||t.includes('analytics')){switchWorkspaceTab('analytics');lyraSetStatus('Advanced telemetry opened.');lyraLog(raw,'Telemetry workspace opened.');return}
      if(t.includes('protocol')){switchWorkspaceTab('protocols');lyraSetStatus('Protocol workspace opened.');lyraLog(raw,'Protocols opened.');return}
      if(t.includes('dashboard')||t.includes('workspace')){switchWorkspaceTab('dashboard');lyraSetStatus('Live workspace opened.');lyraLog(raw,'Workspace opened.');return}
      if(t.includes('cinema')){nexus3ToggleCinema();lyraLog(raw,'Cinema mode toggled.');return}
      if(t.includes('risk')||t.includes('safety')){nexus3ClinicalLens();openLyraHub();lyraSetStatus('Decision Lens refreshed.');lyraLog(raw,'Risk lens refreshed.');return}
      if(t.startsWith('compare'))return lyraCompare(t);
      const metric=lyraMetric(t);if(metric)return lyraApplyMetric(metric.id,metric.value,metric.label);
      if(t.includes('stop')||t.includes('sleep')){if(lyraActive)toggleLyra();else lyraSetStatus('Lyra is already in standby.');return}
      if(t.includes('save note')){openLyraHub();document.getElementById('lyra-note-text')?.focus();lyraSetStatus('Journal ready. Add a learning note.');lyraLog(raw,'Journal ready.');return}
      const matched=lyraMatchPathology(t);if(matched){['custom_ai_desc','custom_ai_cond','custom_ai_plan'].forEach(id=>{const e=document.getElementById(id);if(e)e.value=''});loadPreset(matched);LYRA.contexts=[matched.toUpperCase(),'SIMULATOR','EDUCATIONAL'];lyraSetStatus('Loaded '+matched.toUpperCase()+' • telemetry synchronized.');lyraLog(raw,'Loaded '+matched.toUpperCase());lyraSpeak('Loading '+matched.replace('_',' '),lang);setTimeout(nexus3ClinicalLens,150);return}
      LYRA.confidence=.35;lyraSetStatus('I didn’t catch that. Try pathology, risk, telemetry, compare, or new case.','alert');lyraSpeak(LYRA.lastReply,lang);lyraLog(raw,'Unrecognized command.','alert')
    }
    function submitLyraText(){const e=document.getElementById('lyra-console');if(e){processLyraCommand(e.value,localStorage.getItem('selectedLang')||'en');e.value='';e.focus()}}
    function lyraRunQuick(command){const e=document.getElementById('lyra-console');if(e)e.value=command;processLyraCommand(command,localStorage.getItem('selectedLang')||'en')}
    function toggleLyra(){
      const SpeechRec=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SpeechRec){lyraSetStatus('Voice input is unavailable here. Typed Lyra commands remain active.','alert');document.getElementById('lyra-console')?.focus();return}
      const btn=document.getElementById('lyra-btn'),langCode=localStorage.getItem('selectedLang')||'en';
      if(!lyraActive){recognition=new SpeechRec();recognition.continuous=true;recognition.interimResults=true;recognition.maxAlternatives=3;recognition.lang=langCode==='es'?'es-ES':langCode==='fr'?'fr-FR':'en-US';recognition.onresult=e=>{const r=e.results[e.results.length-1],t=r[0].transcript.trim();lyraSetStatus((r.isFinal?'Heard: ':'Listening: ')+t,'busy');if(r.isFinal)processLyraCommand(t,langCode)};recognition.onerror=e=>lyraSetStatus('Voice error: '+(e.error||'unknown')+'. Typed mode is available.','alert');recognition.onend=()=>{if(lyraActive){try{recognition.start()}catch(err){}}};try{recognition.start();lyraActive=true;btn.innerText='Stop';lyraSetStatus('Listening • command mode active','busy');lyraSpeak('Lyra online. Command mode active.',langCode)}catch(e){lyraSetStatus('Could not start voice recognition. Use typed commands.','alert')}}else{lyraActive=false;try{recognition.stop()}catch(e){}btn.innerText='Wake';lyraSetStatus('Standby • ready for command')}openLyraHub()}
    const PRESETS = {
        healthy:      {vt: 500, rr: 14, pip: 20, pplat: 14, peep: 5,  flow: 60, fio2: 30, ie: 2.0, cao2: 19.8, cvo2: 14.8, cco2: 20.4, peco2: 28, vco2: 200, hco3: 24},
        ards:         {vt: 350, rr: 28, pip: 38, pplat: 32, peep: 14, flow: 50, fio2: 80, ie: 1.5, cao2: 15.2, cvo2: 11.2, cco2: 20.1, peco2: 18, vco2: 240, hco3: 20},
        copd:         {vt: 520, rr: 10, pip: 32, pplat: 16, peep: 5,  flow: 45, fio2: 35, ie: 4.0, cao2: 18.5, cvo2: 14.2, cco2: 20.2, peco2: 24, vco2: 190, hco3: 31},
        asthma:       {vt: 450, rr: 12, pip: 45, pplat: 17, peep: 5,  flow: 40, fio2: 40, ie: 5.0, cao2: 19.2, cvo2: 14.1, cco2: 20.3, peco2: 25, vco2: 210, hco3: 24},
        fibrosis:     {vt: 350, rr: 26, pip: 35, pplat: 33, peep: 8,  flow: 55, fio2: 45, ie: 1.5, cao2: 17.5, cvo2: 13.0, cco2: 20.1, peco2: 22, vco2: 220, hco3: 24},
        pe:           {vt: 500, rr: 28, pip: 22, pplat: 15, peep: 5,  flow: 60, fio2: 50, ie: 2.0, cao2: 16.0, cvo2: 11.0, cco2: 20.0, peco2: 12, vco2: 200, hco3: 24},
        pneumonia:    {vt: 400, rr: 22, pip: 28, pplat: 22, peep: 10, flow: 50, fio2: 60, ie: 2.0, cao2: 16.5, cvo2: 12.0, cco2: 20.2, peco2: 20, vco2: 230, hco3: 22},
        neuro:        {vt: 250, rr: 10, pip: 15, pplat: 10, peep: 5,  flow: 40, fio2: 21, ie: 2.0, cao2: 18.0, cvo2: 13.5, cco2: 20.4, peco2: 35, vco2: 180, hco3: 26},
        obesity:      {vt: 400, rr: 18, pip: 30, pplat: 26, peep: 12, flow: 50, fio2: 30, ie: 2.0, cao2: 18.5, cvo2: 14.0, cco2: 20.0, peco2: 35, vco2: 250, hco3: 32},
        pneumothorax: {vt: 300, rr: 30, pip: 45, pplat: 40, peep: 5,  flow: 60, fio2: 90, ie: 1.0, cao2: 14.0, cvo2: 10.0, cco2: 20.0, peco2: 15, vco2: 220, hco3: 20},
        edema:        {vt: 400, rr: 24, pip: 30, pplat: 25, peep: 12, flow: 50, fio2: 50, ie: 2.0, cao2: 16.5, cvo2: 12.0, cco2: 20.0, peco2: 20, vco2: 210, hco3: 24},
        cf:           {vt: 450, rr: 20, pip: 35, pplat: 20, peep: 8,  flow: 50, fio2: 45, ie: 3.0, cao2: 17.0, cvo2: 12.5, cco2: 20.2, peco2: 22, vco2: 220, hco3: 28},
        kypho:        {vt: 250, rr: 24, pip: 35, pplat: 32, peep: 5,  flow: 40, fio2: 30, ie: 2.0, cao2: 18.0, cvo2: 13.5, cco2: 20.4, peco2: 32, vco2: 190, hco3: 29},
        bronch:       {vt: 480, rr: 16, pip: 28, pplat: 18, peep: 5,  flow: 45, fio2: 35, ie: 2.5, cao2: 18.0, cvo2: 13.0, cco2: 20.0, peco2: 24, vco2: 200, hco3: 26},
        mild_ards:    {vt: 400, rr: 20, pip: 28, pplat: 24, peep: 10, flow: 55, fio2: 50, ie: 2.0, cao2: 17.5, cvo2: 13.0, cco2: 20.2, peco2: 22, vco2: 210, hco3: 24},
        atelectasis:  {vt: 380, rr: 20, pip: 26, pplat: 22, peep: 5,  flow: 50, fio2: 40, ie: 2.0, cao2: 18.2, cvo2: 13.8, cco2: 20.3, peco2: 26, vco2: 200, hco3: 24},
        flail:        {vt: 400, rr: 26, pip: 28, pplat: 20, peep: 8,  flow: 50, fio2: 40, ie: 2.0, cao2: 17.8, cvo2: 13.0, cco2: 20.0, peco2: 24, vco2: 210, hco3: 23},
        p_htn:        {vt: 450, rr: 22, pip: 25, pplat: 18, peep: 5,  flow: 55, fio2: 50, ie: 2.0, cao2: 15.0, cvo2: 10.0, cco2: 19.5, peco2: 18, vco2: 180, hco3: 22},
        co_poison:    {vt: 500, rr: 16, pip: 20, pplat: 14, peep: 5,  flow: 60, fio2: 100,ie: 2.0, cao2: 12.0, cvo2: 8.0,  cco2: 20.0, peco2: 30, vco2: 200, hco3: 20},
        ards_mod:     {vt: 380, rr: 24, pip: 32, pplat: 28, peep: 12, flow: 55, fio2: 60, ie: 1.5, cao2: 16.5, cvo2: 12.0, cco2: 20.1, peco2: 20, vco2: 230, hco3: 22}
    };

    function loadPreset(type) {
        if (!type || type === "custom") return;
        const data = PRESETS[type];
        document.getElementById('preset_id').value = type;
        document.getElementById('preset-dropdown').value = type;
        
        const c_desc = document.getElementById('custom_ai_desc'); if(c_desc) c_desc.value = '';
        const c_cond = document.getElementById('custom_ai_cond'); if(c_cond) c_cond.value = '';
        const c_plan = document.getElementById('custom_ai_plan'); if(c_plan) c_plan.value = '';
        
        document.getElementById('vt_input').value = data.vt;
        document.getElementById('rr').value = data.rr;
        document.getElementById('pip').value = data.pip;
        document.getElementById('pplat').value = data.pplat;
        document.getElementById('peep').value = data.peep;
        document.getElementById('peak_flow').value = data.flow;
        document.getElementById('fio2').value = data.fio2;
        document.getElementById('ie_ratio').value = data.ie;
        document.getElementById('cao2').value = data.cao2;
        document.getElementById('cvo2').value = data.cvo2;
        document.getElementById('cco2').value = data.cco2;
        document.getElementById('peco2').value = data.peco2;
        document.getElementById('vco2').value = data.vco2;
        document.getElementById('hco3_input').value = data.hco3;
        
        document.getElementById('calc-form').submit();
    }
</script>
"""

LOGIN_HTML = GLOBAL_CSS_JS + BACKGROUND_SVG + """
<body class="flex items-center justify-center min-h-screen">
    <div class="glass-panel p-10 rounded-3xl w-full max-w-md text-center shadow-2xl border-t border-cyan-500/30">
        <h1 class="text-5xl font-black text-white mb-2" data-i18n="brand">AERO<span class="text-cyan-400">LUNG</span></h1>
        <p class="text-slate-400 text-xs mb-8 tracking-wider uppercase">Advanced Pulmonary Simulation Suite</p>
        <form action="/login" method="POST" class="space-y-4 text-left mt-4">
            <div><label class="block text-[10px] font-bold text-slate-400 uppercase tracking-widest mb-1">Architect ID</label><input type="text" name="username" class="w-full glass-input px-4 py-3 rounded-xl text-sm" required></div>
            <div><label class="block text-[10px] font-bold text-slate-400 uppercase tracking-widest mb-1">Passkey</label><input type="password" name="password" class="w-full glass-input px-4 py-3 rounded-xl text-sm" required></div>
            <button type="submit" class="w-full mt-6 py-3.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 transition-colors font-bold text-white uppercase text-xs tracking-widest shadow-lg glow-cyan">Initialize Access</button>
        </form>
    </div>
</body>
"""

SETTINGS_HTML = GLOBAL_CSS_JS + BACKGROUND_SVG + """
<body class="flex items-center justify-center relative flex-col min-h-screen">
    <nav class="glass-panel w-full bg-slate-950/90 py-4 px-8 flex justify-between absolute top-0 z-50 border-b border-white/10">
        <h1 class="text-2xl font-black tracking-tighter text-white" data-i18n="brand">AERO<span class="text-cyan-400">LUNG</span></h1>
        <a href="/dashboard" class="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 transition-colors text-white text-xs font-bold uppercase tracking-wider" data-i18n="return_dash">Return to Dashboard</a>
    </nav>
    <div class="glass-panel rounded-3xl p-10 w-full max-w-lg mt-20">
        <h2 class="text-3xl font-black text-white mb-2 uppercase" data-i18n="settings">Settings</h2>
        <p class="text-slate-400 text-xs mb-6 uppercase tracking-wider">Configure System Security Parameters</p>
        <form action="/settings" method="POST" class="space-y-5 text-left">
            <div><label class="block text-[10px] font-bold text-cyan-400 uppercase tracking-widest mb-2">New Architect ID</label><input type="text" name="new_username" class="w-full glass-input px-5 py-4 rounded-xl font-mono text-sm"></div>
            <div><label class="block text-[10px] font-bold text-cyan-400 uppercase tracking-widest mb-2">New Passkey</label><input type="password" name="new_password" class="w-full glass-input px-5 py-4 rounded-xl font-mono text-sm"></div>
            <button type="submit" class="w-full py-4 rounded-xl bg-cyan-600 hover:bg-cyan-500 transition-colors font-bold text-white uppercase text-xs tracking-widest mt-4 shadow-lg glow-cyan">Save Configuration</button>
        </form>
    </div>
</body>
"""

DASHBOARD_HTML = GLOBAL_CSS_JS + BACKGROUND_SVG + """
<body class="min-h-screen flex flex-col">
    <!-- TOP NAVIGATION BAR -->
    <header class="glass-panel w-full bg-slate-950/90 py-3.5 px-8 flex flex-wrap justify-between items-center border-b border-white/10 z-50">
        <div class="flex items-center space-x-6">
            <h1 class="text-2xl font-black tracking-tighter text-white" data-i18n="brand">AERO<span class="text-cyan-400">LUNG</span></h1>
            <div class="hidden md:flex space-x-2 border-l border-white/10 pl-6">
                <button onclick="switchWorkspaceTab('dashboard')" id="tab-dashboard" class="workspace-tab active px-4 py-2 rounded-xl text-xs font-bold uppercase tracking-wider text-slate-300 border border-transparent" data-i18n="tab_dashboard">Live Workspace</button>
                <button onclick="switchWorkspaceTab('analytics')" id="tab-analytics" class="workspace-tab px-4 py-2 rounded-xl text-xs font-bold uppercase tracking-wider text-slate-300 border border-transparent" data-i18n="tab_analytics">Advanced Telemetry</button>
                <button onclick="switchWorkspaceTab('protocols')" id="tab-protocols" class="workspace-tab px-4 py-2 rounded-xl text-xs font-bold uppercase tracking-wider text-slate-300 border border-transparent" data-i18n="tab_protocols">Clinical Protocols</button>
            </div>
        </div>
        
        <div class="flex items-center space-x-6">
            <div class="hidden lg:block text-right font-mono text-xs">
                <div id="clock-time" class="text-cyan-400 font-bold text-sm">00:00:00</div>
                <div class="text-slate-400 text-[10px]"><span id="clock-day">Day</span>, <span id="clock-date">Date</span></div>
            </div>
            <div class="flex space-x-2 bg-black/40 p-1.5 rounded-xl border border-white/10">
                <button onclick="changeLanguage('en')" class="px-2.5 py-1 rounded-lg text-xs font-bold text-slate-300 hover:text-white hover:bg-white/10 transition">EN</button>
                <button onclick="changeLanguage('es')" class="px-2.5 py-1 rounded-lg text-xs font-bold text-slate-300 hover:text-white hover:bg-white/10 transition">ES</button>
                <button onclick="changeLanguage('fr')" class="px-2.5 py-1 rounded-lg text-xs font-bold text-slate-300 hover:text-white hover:bg-white/10 transition">FR</button>
            </div>
            <div class="flex items-center space-x-2 border-l border-white/10 pl-4">
                <a href="/settings" class="p-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 transition text-slate-300 hover:text-white text-xs font-bold" title="Settings">⚙️</a>
                <a href="/logout" class="px-4 py-2.5 rounded-xl bg-rose-600/20 hover:bg-rose-600/40 border border-rose-500/30 text-rose-300 transition text-xs font-bold uppercase tracking-wider" data-i18n="logout">Logout</a>
            </div>
        </div>
    </header>

    <!-- MAIN CONTENT AREA -->
    <main class="flex-1 p-6 md:p-8 max-w-[1600px] w-full mx-auto space-y-6">
        
        <!-- VENTILATOR ALARM BANNER -->
        <div id="alarm-banner" class="hidden"></div>

        <!-- WORKSPACE TAB 1: LIVE WORKSPACE -->
        <div id="section-dashboard" class="workspace-section space-y-6">
            
            <!-- CONTROLS & NLP SCANNER HEADER -->
            <div class="resp-toolbar grid grid-cols-1 lg:grid-cols-3 gap-6">
                <!-- Pathology Preset Selector -->
                <div class="glass-panel p-6 rounded-3xl flex flex-col justify-between">
                    <div>
                        <h2 class="text-xs font-bold text-cyan-400 uppercase tracking-widest mb-3" data-i18n="db_title">Respiratory model</h2>
                        <select id="preset-dropdown" onchange="loadPreset(this.value)" class="w-full glass-input px-4 py-3 rounded-xl text-sm font-semibold">
                            <option value="custom" data-i18n="select_preset">-- Select Pathology --</option>
                            {% for key in DISEASE_PROFILES.keys() %}
                            <option value="{{ key }}" {% if result.preset_id == key %}selected{% endif %}>{{ DISEASE_PROFILES[key].condition }}</option>
                            {% endfor %}
                        </select>
                    </div>
                    <button onclick="document.getElementById('notes-modal').classList.remove('hidden')" class="w-full mt-4 py-3 rounded-xl bg-cyan-600 hover:bg-cyan-500 transition font-bold text-white text-xs uppercase tracking-wider shadow-lg glow-cyan" data-i18n="btn_scan">Analyze educational notes</button>
                </div>
                <!-- Minimal Lyra / Siri-like Assistant -->
                <div class="glass-panel p-5 rounded-3xl flex items-center justify-between gap-4">
                    <div class="flex items-center gap-4 min-w-0">
                        <button onclick="lyraUltimateOpen()" class="siri-orb !w-14 !h-14 shrink-0" aria-label="Open Lyra"></button>
                        <div class="min-w-0"><div class="text-xs font-black text-white">Lyra</div><p id="lyra-status" class="text-[11px] text-slate-400 truncate">Ready when you are</p></div>
                    </div>
                    <button id="lyra-btn" onclick="lyraUltimateOpen()" class="px-4 py-2.5 rounded-2xl bg-violet-500/10 border border-violet-400/20 text-violet-200 text-[10px] font-black uppercase tracking-widest">Ask</button>
                </div>

                <!-- Export & Config Copy -->
                <div class="glass-panel p-6 rounded-3xl flex flex-col justify-between">
                    <div>
                        <h2 class="text-xs font-bold text-emerald-400 uppercase tracking-widest mb-1">Current configuration</h2>
                        <p class="text-xs text-slate-300 font-mono">Active Model Sync ID: <span class="text-white font-bold uppercase">{{ result.preset_id }}</span></p>
                    </div>
                    <button id="copy-btn" onclick="copyConfiguration()" class="w-full py-3 rounded-xl bg-slate-800 hover:bg-slate-700 border border-white/10 transition font-bold text-white text-xs uppercase tracking-wider" data-i18n="copy_btn">Copy Config</button>
                </div>
            </div>

            <!-- SIMULATION FORM & DIAGNOSTIC CORE -->
            <div class="resp-simulation grid grid-cols-1 lg:grid-cols-12 gap-6">
                <!-- Ventilator Parameters Input Form -->
                <div class="lg:col-span-4 glass-panel p-6 rounded-3xl">
                    <h3 class="text-xs font-bold text-slate-400 uppercase tracking-widest mb-4" data-i18n="override">Simulation parameters</h3>
                    <form id="calc-form" action="/dashboard" method="POST" class="space-y-3.5">
                        <input type="hidden" id="preset_id" name="preset_id" value="{{ result.preset_id }}">
                        <input type="hidden" id="custom_ai_desc" name="custom_desc" value="">
                        <input type="hidden" id="custom_ai_cond" name="custom_cond" value="">
                        <input type="hidden" id="custom_ai_plan" name="custom_plan_str" value="">
                        
                        <div class="grid grid-cols-2 gap-3">
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">Tidal Vol (mL)</label><input type="number" step="10" id="vt_input" name="vt_input" value="{{ request.form.get('vt_input', 500) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">Resp Rate (/m)</label><input type="number" step="1" id="rr" name="rr" value="{{ request.form.get('rr', 14) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                        </div>
                        <div class="grid grid-cols-3 gap-2">
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">PIP</label><input type="number" step="1" id="pip" name="pip" value="{{ request.form.get('pip', 20) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">Pplat</label><input type="number" step="1" id="pplat" name="pplat" value="{{ request.form.get('pplat', 14) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">PEEP</label><input type="number" step="1" id="peep" name="peep" value="{{ request.form.get('peep', 5) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                        </div>
                        <div class="grid grid-cols-3 gap-2">
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">Flow (L/m)</label><input type="number" step="5" id="peak_flow" name="peak_flow" value="{{ request.form.get('peak_flow', 60) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">FiO2 (%)</label><input type="number" step="1" id="fio2" name="fio2" value="{{ request.form.get('fio2', 30) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">I:E Ratio</label><input type="number" step="0.1" id="ie_ratio" name="ie_ratio" value="{{ request.form.get('ie_ratio', 2.0) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                        </div>
                        <div class="grid grid-cols-3 gap-2">
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">CaO2</label><input type="number" step="0.1" id="cao2" name="cao2" value="{{ request.form.get('cao2', 19.8) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">CvO2</label><input type="number" step="0.1" id="cvo2" name="cvo2" value="{{ request.form.get('cvo2', 14.8) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">CcO2</label><input type="number" step="0.1" id="cco2" name="cco2" value="{{ request.form.get('cco2', 20.4) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                        </div>
                        <div class="grid grid-cols-3 gap-2">
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">PetCO2</label><input type="number" step="1" id="peco2" name="peco2" value="{{ request.form.get('peco2', 28) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">VCO2</label><input type="number" step="10" id="vco2" name="vco2" value="{{ request.form.get('vco2', 200) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                            <div><label class="block text-[10px] font-bold text-slate-400 mb-1 uppercase">HCO3</label><input type="number" step="0.5" id="hco3_input" name="hco3_input" value="{{ request.form.get('hco3_input', 24) }}" class="w-full glass-input p-2.5 rounded-xl font-mono text-xs"></div>
                        </div>
                        <button type="submit" class="w-full py-3.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 transition font-bold text-white uppercase text-xs tracking-widest mt-2 shadow-lg glow-cyan">Run simulation</button>
                    </form>
                </div>

                <!-- Diagnostic Breakdown & Metrics -->
                <div class="lg:col-span-8 space-y-6">
                    <!-- AI Diagnosis Banner -->
                    <div class="glass-panel p-6 rounded-3xl border-l-4 border-cyan-400">
                        <span class="text-[10px] font-bold text-cyan-400 uppercase tracking-widest" data-i18n="primary_diag">Simulated condition</span>
                        <h2 id="ai-cond" class="text-2xl font-black text-white mt-1 mb-2">{{ result.ai_condition }}</h2>
                        <p id="ai-desc" class="text-sm text-slate-300 leading-relaxed">{{ result.ai_description }}</p>
                    </div>

                    <!-- Metrics Grid -->
                    <div class="resp-metrics grid grid-cols-2 md:grid-cols-4 gap-4">
                        <div class="glass-panel p-5 rounded-2xl text-center">
                            <span class="text-[10px] font-bold text-slate-400 uppercase tracking-widest" data-i18n="comp">Compliance</span>
                            <div class="text-2xl font-black text-cyan-400 font-mono mt-1"><span id="val-compliance">{{ result.compliance }}</span> <span class="text-xs text-slate-400">mL/cm</span></div>
                        </div>
                        <div class="glass-panel p-5 rounded-2xl text-center">
                            <span class="text-[10px] font-bold text-slate-400 uppercase tracking-widest" data-i18n="res">Resistance</span>
                            <div class="text-2xl font-black text-cyan-400 font-mono mt-1"><span id="val-resistance">{{ result.resistance }}</span> <span class="text-xs text-slate-400">cm/L/s</span></div>
                        </div>
                        <div class="glass-panel p-5 rounded-2xl text-center">
                            <span class="text-[10px] font-bold text-slate-400 uppercase tracking-widest" data-i18n="dead">Dead Space</span>
                            <div class="text-2xl font-black text-cyan-400 font-mono mt-1"><span id="val-dead">{{ result.vd_vt }}</span> <span class="text-xs text-slate-400">%</span></div>
                        </div>
                        <div class="glass-panel p-5 rounded-2xl text-center">
                            <span class="text-[10px] font-bold text-slate-400 uppercase tracking-widest" data-i18n="shunt">Shunt</span>
                            <div class="text-2xl font-black text-cyan-400 font-mono mt-1"><span id="val-shunt">{{ result.shunt }}</span> <span class="text-xs text-slate-400">%</span></div>
                        </div>
                    </div>

                    <!-- Hidden Data Elements for Real-Time Alarm Monitor -->
                    <div class="hidden">
                        <span id="val-pplat">{{ result.compliance and (request.form.get('vt_input', 500)|float / result.compliance) + request.form.get('peep', 5)|float or 15 }}</span>
                        <span id="val-pao2">{{ result.pao2 }}</span>
                    </div>

                    <!-- Action Plan -->
                    <div class="glass-panel p-6 rounded-3xl">
                        <h3 class="text-xs font-bold text-cyan-400 uppercase tracking-widest mb-3" data-i18n="action_plan">Action Plan</h3>
                        <ul class="space-y-2">
                            {% for sol in result.ai_solutions %}
                            <li class="flex items-start text-xs text-slate-300 leading-relaxed bg-black/30 p-3 rounded-xl border border-white/5">
                                <span class="text-cyan-400 font-bold mr-2">›</span> {{ sol }}
                            </li>
                            {% endfor %}
                        </ul>
                    </div>
                </div>
            </div>
        </div>

        <!-- WORKSPACE TAB 2: ADVANCED TELEMETRY & WAVEFORMS -->
        <div id="section-analytics" class="workspace-section space-y-6 hidden">
            <div class="grid grid-cols-1 md:grid-cols-3 gap-6">
                <div class="glass-panel p-6 rounded-3xl text-center">
                    <span class="text-[10px] font-bold text-slate-400 uppercase tracking-widest" data-i18n="abg">Arterial Blood Gas</span>
                    <div class="mt-3 font-mono text-sm space-y-1">
                        <div>pH: <span id="val-ph" class="text-cyan-400 font-bold">{{ result.ph }}</span></div>
                        <div>PaCO2: <span id="val-paco2" class="text-cyan-400 font-bold">{{ result.paco2 }} mmHg</span></div>
                        <div>PaO2: <span class="text-cyan-400 font-bold">{{ result.pao2 }} mmHg</span></div>
                        <div>HCO3: <span class="text-cyan-400 font-bold">{{ result.hco3 }} mEq/L</span></div>
                    </div>
                </div>
                <div class="glass-panel p-6 rounded-3xl text-center md:col-span-2 flex flex-col justify-center">
                    <span class="text-[10px] font-bold text-slate-400 uppercase tracking-widest" data-i18n="mech_exp">Mechanics Explained</span>
                    <div class="mt-2 text-sm text-slate-300 font-mono">{{ result.acid_base_status }}</div>
                </div>
            </div>

            <!-- Waveform Telemetry Chart -->
            <div class="glass-panel p-6 rounded-3xl">
                <h3 class="text-xs font-bold text-cyan-400 uppercase tracking-widest mb-4" data-i18n="graphs">Waveform Analytics</h3>
                <div class="relative h-[350px] w-full">
                    <canvas id="waveformChart"></canvas>
                </div>
            </div>
        </div>

        <!-- WORKSPACE TAB 3: CLINICAL PROTOCOLS -->
        <div id="section-protocols" class="workspace-section space-y-6 hidden">
            <div class="glass-panel p-8 rounded-3xl space-y-4">
                <h2 class="text-xl font-black text-white uppercase" data-i18n="tab_protocols">Clinical Protocols & Safety Directives</h2>
                <p class="text-xs text-slate-300 leading-relaxed">These simplified educational presets are not clinically validated, and must not be used to select treatment or ventilator settings for a real patient. Verify ventilator alarms and inspect patient circuit integrity continuously.</p>
                <div class="grid grid-cols-1 md:grid-cols-2 gap-4 pt-4">
                    <div class="p-4 rounded-2xl bg-black/40 border border-white/10">
                        <h4 class="text-xs font-bold text-cyan-400 uppercase mb-1">Barotrauma Prevention</h4>
                        <p class="text-[11px] text-slate-400">Keep plateau pressures (Pplat) below 30 cmH2O and driving pressure below 15 cmH2O during volume control modes.</p>
                    </div>
                    <div class="p-4 rounded-2xl bg-black/40 border border-white/10">
                        <h4 class="text-xs font-bold text-cyan-400 uppercase mb-1">Permissive Hypercapnia</h4>
                        <p class="text-[11px] text-slate-400">Accept gradual rises in PaCO2 as long as arterial pH remains strictly above 7.20 to prevent volutrauma.</p>
                    </div>
                </div>
            </div>
        </div>

    </main>


    <div id="lyra-hub" class="fixed inset-0 z-[120] hidden siri-overlay items-center justify-center p-5">
      <div class="w-full max-w-2xl text-center">
        <button onclick="closeLyraHub()" class="absolute top-6 right-6 w-10 h-10 rounded-full bg-white/5 border border-white/10 text-slate-300">✕</button>
        <div class="text-[10px] uppercase tracking-[.35em] text-violet-300 font-black">LYRA</div>
        <div id="lyra-siri-orb" class="siri-orb mx-auto mt-8"></div>
        <div id="lyra-mode" class="mt-7 text-2xl md:text-4xl font-black text-white">Ready when you are</div>
        <div id="lyra-confidence" class="hidden">100%</div>
        <p id="lyra-siri-reply" class="mt-3 text-sm md:text-base text-slate-400 max-w-xl mx-auto min-h-[48px]">Ask for a pathology, telemetry, risk, a comparison, or a learning case.</p>
        <div class="mt-8 flex justify-center gap-3">
          <button id="lyra-voice-btn" onclick="toggleLyra()" class="px-6 py-3 rounded-full bg-white text-slate-950 text-xs font-black uppercase tracking-widest shadow-2xl">Tap to Talk</button>
          <button onclick="lyraToggleVoice()" class="px-5 py-3 rounded-full bg-white/5 border border-white/10 text-slate-200 text-xs font-bold">Voice</button>
        </div>
        <div class="mt-6 max-w-xl mx-auto flex gap-2">
          <input id="lyra-console" onkeydown="if(event.key==='Enter')submitLyraText()" placeholder="Or type to Lyra…" class="flex-1 glass-input px-4 py-3 rounded-full text-xs text-center">
          <button onclick="submitLyraText()" class="px-5 rounded-full bg-violet-600 text-white text-xs font-black">Send</button>
        </div>
        <div class="mt-5 flex flex-wrap justify-center gap-2">
          <button onclick="lyraRunQuick('load ARDS')" class="lyra-chip">ARDS</button>
          <button onclick="lyraRunQuick('show risk')" class="lyra-chip">Risk</button>
          <button onclick="lyraRunQuick('show telemetry')" class="lyra-chip">Telemetry</button>
          <button onclick="lyraRunQuick('compare COPD vs ARDS')" class="lyra-chip">Compare</button>
          <button onclick="lyraRunQuick('new case')" class="lyra-chip">Case</button>
        </div>
      </div>
    </div>
    <section id="operator-deck" class="hidden"></section>
<style>.lyra-chip,.deck-btn{padding:.55rem .7rem;border-radius:.75rem;background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.08);font-size:9px;font-weight:900;letter-spacing:.12em;text-transform:uppercase;color:#cbd5e1;transition:.18s}.lyra-chip:hover,.deck-btn:hover{transform:translateY(-1px);border-color:rgba(139,92,246,.35);background:rgba(139,92,246,.08);color:white}.lyra-history-item{padding:.7rem .8rem;border-radius:.9rem;background:rgba(255,255,255,.025);border:1px solid rgba(255,255,255,.055);font-size:10px}</style><script>function lyraHubRun(){const e=document.getElementById('lyra-hub-input');if(!e)return;const v=e.value.trim();if(!v)return;processLyraCommand(v,localStorage.getItem('selectedLang')||'en');e.value='';renderLyraHub()}async function lyraSaveNote(){const title=document.getElementById('lyra-note-title')?.value||'Lyra learning note',note=document.getElementById('lyra-note-text')?.value||'';if(!note.trim()){lyraSetStatus('Enter a note before saving.','alert');return}try{const r=await fetch('/api/nexus/journal',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title,note,tag:'lyra'})});if(!r.ok)throw new Error();lyraSetStatus('Journal note saved.');lyraLog('save note','Journal note saved.');document.getElementById('lyra-note-text').value='';renderLyraHub()}catch(e){lyraSetStatus('Could not save the journal note.','alert')}}</script>

    <button id="advanced-tools-fab" onclick="openAdvancedTools()" class="fixed right-5 bottom-5 z-[95] w-13 h-13 rounded-full bg-slate-950/95 border border-cyan-400/20 text-cyan-300 shadow-[0_0_30px_rgba(34,211,238,.15)] hover:bg-slate-900 hover:scale-105 transition" title="Advanced Clinical Studio">✦</button>
    <div id="advanced-tools" class="fixed inset-0 z-[110] hidden bg-black/75 backdrop-blur-xl p-4 sm:p-6 items-center justify-center">
      <div class="w-full max-w-4xl rounded-[2rem] glass-panel p-5 sm:p-7 border border-white/10 shadow-[0_30px_120px_rgba(0,0,0,.65)] max-h-[90vh] overflow-y-auto">
        <div class="flex items-start justify-between gap-4">
          <div>
            <div class="text-[10px] uppercase tracking-[.32em] text-cyan-300 font-black">AEROLUNG // STUDIO</div>
            <div class="text-2xl sm:text-3xl font-black text-white mt-1">Advanced Clinical Tools</div>
            <p class="text-xs text-slate-400 mt-2 max-w-2xl">Deep analysis without filling the main workspace. Open a tool only when you need it.</p>
          </div>
          <button onclick="closeAdvancedTools()" class="w-10 h-10 rounded-full bg-white/5 border border-white/10 text-slate-300 hover:text-white">✕</button>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-6">
          <button class="studio-card" onclick="studioRun('optimizer')"><div class="studio-icon">◈</div><div><b>Ventilator Optimizer</b><span>Analyze Pplat, driving pressure, FiO₂, RR and generate guardrail suggestions.</span></div></button>
          <button class="studio-card" onclick="studioRun('abg')"><div class="studio-icon">◉</div><div><b>ABG Intelligence</b><span>Interpret pH, PaCO₂ and HCO₃ with a compact acid–base explanation.</span></div></button>
          <button class="studio-card" onclick="studioRun('oxygen')"><div class="studio-icon">◇</div><div><b>Oxygenation Lab</b><span>Display P/F ratio, shunt context and an oxygenation severity readout.</span></div></button>
          <button class="studio-card" onclick="studioRun('waveform')"><div class="studio-icon">∿</div><div><b>Waveform Lab</b><span>Jump directly to the high-resolution pressure / volume waveform workspace.</span></div></button>
          <button class="studio-card" onclick="studioRun('compare')"><div class="studio-icon">⇄</div><div><b>Pathology Compare</b><span>Compare two major pulmonary patterns through Lyra without cluttering the dashboard.</span></div></button>
          <button class="studio-card" onclick="studioRun('case')"><div class="studio-icon">✧</div><div><b>Scenario Lab</b><span>Launch a challenging learning case and load it into the simulator.</span></div></button>
          <button class="studio-card" onclick="studioRun('record')"><div class="studio-icon">▣</div><div><b>Clinical Record Analyzer</b><span>Analyze a narrative and map the strongest supported respiratory pattern.</span></div></button>
          <button class="studio-card" onclick="studioRun('ledger')"><div class="studio-icon">◫</div><div><b>Simulation Ledger</b><span>Review longitudinal runs and export your learning / simulation history.</span></div></button>
          <button class="studio-card" onclick="studioRun('protocols')"><div class="studio-icon">✓</div><div><b>Protocol Library</b><span>Open safety directives and core ventilator protocol references.</span></div></button>
        </div>
        <div id="studio-result" class="hidden mt-5 rounded-2xl bg-black/30 border border-white/10 p-5">
          <div class="flex items-center justify-between gap-3"><div><div id="studio-result-kicker" class="text-[9px] uppercase tracking-[.25em] text-cyan-300 font-black"></div><h3 id="studio-result-title" class="text-lg font-black text-white mt-1"></h3></div><button onclick="document.getElementById('studio-result').classList.add('hidden')" class="text-slate-500 hover:text-white">✕</button></div>
          <div id="studio-result-body" class="mt-4 text-sm text-slate-300 leading-6"></div>
        </div>
      </div>
    </div>
    <style>
      #nexus3-hero,#nexus3-mission,#operator-deck{display:none!important}
      #advanced-tools{display:none}
      #advanced-tools.flex{display:flex!important}
      #advanced-tools.hidden{display:none!important}
      #lyra-hub.hidden{display:none!important}
      #lyra-hub.flex{display:flex!important}
      .studio-card{display:flex;gap:.9rem;align-items:flex-start;text-align:left;padding:1rem;border-radius:1.2rem;background:linear-gradient(180deg,rgba(255,255,255,.045),rgba(255,255,255,.02));border:1px solid rgba(255,255,255,.08);color:#e2e8f0;transition:.2s}
      .studio-card:hover{transform:translateY(-2px);border-color:rgba(34,211,238,.28);background:linear-gradient(180deg,rgba(34,211,238,.08),rgba(255,255,255,.02));box-shadow:0 14px 35px rgba(0,0,0,.25)}
      .studio-card b{display:block;font-size:.85rem;color:#fff}.studio-card span{display:block;margin-top:.28rem;font-size:.68rem;line-height:1.35rem;color:#94a3b8}
      .studio-icon{width:2rem;height:2rem;display:grid;place-items:center;border-radius:.8rem;background:rgba(34,211,238,.08);border:1px solid rgba(34,211,238,.14);color:#67e8f9;font-weight:900;flex:0 0 auto}
    </style>
    <script>
      function studioEsc(v){return String(v??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]))}
      function studioSet(title,body,kicker='ADVANCED ANALYSIS'){const r=document.getElementById('studio-result');document.getElementById('studio-result-kicker').innerText=kicker;document.getElementById('studio-result-title').innerText=title;document.getElementById('studio-result-body').innerHTML=body;r.classList.remove('hidden')}
      function studioRead(id,d=0){const n=parseFloat(document.getElementById(id)?.value);return Number.isFinite(n)?n:d}
      function studioRun(tool){
        if(tool==='optimizer'){
          const vt=studioRead('vt_input',500),rr=studioRead('rr',14),pplat=studioRead('pplat',15),peep=studioRead('peep',5),fio2=studioRead('fio2',30),drive=pplat-peep,flags=[];
          if(pplat>30)flags.push('Plateau pressure is above 30 cmH₂O.'); if(drive>15)flags.push('Driving pressure is above 15 cmH₂O.'); if(rr>30)flags.push('Respiratory rate is elevated.'); if(fio2>60)flags.push('FiO₂ is high and should be interpreted with oxygenation context.');
          studioSet('Ventilator Optimizer',`<div class='grid grid-cols-2 md:grid-cols-4 gap-3 mb-4'><div class='p-3 rounded-xl bg-white/5'><span class='text-[9px] text-slate-500 uppercase'>VT</span><b class='block mt-1 text-cyan-300'>${vt.toFixed(0)} mL</b></div><div class='p-3 rounded-xl bg-white/5'><span class='text-[9px] text-slate-500 uppercase'>RR</span><b class='block mt-1 text-cyan-300'>${rr.toFixed(0)}</b></div><div class='p-3 rounded-xl bg-white/5'><span class='text-[9px] text-slate-500 uppercase'>Pplat</span><b class='block mt-1 text-cyan-300'>${pplat.toFixed(1)}</b></div><div class='p-3 rounded-xl bg-white/5'><span class='text-[9px] text-slate-500 uppercase'>ΔP</span><b class='block mt-1 text-cyan-300'>${drive.toFixed(1)}</b></div></div>${flags.length?`<div class='text-amber-200'>${flags.map(x=>`<div class='mb-2'>• ${studioEsc(x)}</div>`).join('')}</div>`:`<div class='text-emerald-300'>✓ No configured ventilator guardrail is currently triggered.</div>`}<div class='mt-3 text-xs text-slate-500'>Educational decision-support only; interpret with patient context and local protocols.</div>`,'VENTILATOR SAFETY')
        }
        if(tool==='abg'){
          const ph=parseFloat('{{ result.ph }}')||7.4,co2=parseFloat('{{ result.paco2 }}')||40,hco3=parseFloat('{{ result.hco3 }}')||24; let primary='Near-normal acid–base state'; if(ph<7.35)primary=co2>45?'Respiratory acidosis pattern':'Metabolic acidosis pattern'; else if(ph>7.45)primary=co2<35?'Respiratory alkalosis pattern':'Metabolic alkalosis pattern'; studioSet('ABG Intelligence',`<div class='grid grid-cols-3 gap-3 mb-4'><div class='p-4 rounded-xl bg-white/5 text-center'><span class='text-[9px] text-slate-500'>pH</span><b class='block text-violet-300 text-xl mt-1'>${ph.toFixed(2)}</b></div><div class='p-4 rounded-xl bg-white/5 text-center'><span class='text-[9px] text-slate-500'>PaCO₂</span><b class='block text-cyan-300 text-xl mt-1'>${co2.toFixed(1)}</b></div><div class='p-4 rounded-xl bg-white/5 text-center'><span class='text-[9px] text-slate-500'>HCO₃</span><b class='block text-emerald-300 text-xl mt-1'>${hco3.toFixed(1)}</b></div></div><div class='text-white font-bold'>${studioEsc(primary)}</div><div class='mt-2 text-xs text-slate-500'>Uses the simulator’s current calculated ABG values.</div>`,'ACID–BASE')
        }
        if(tool==='oxygen'){
          const pao2=parseFloat(document.getElementById('val-pao2')?.innerText||'90')||90,fio2=studioRead('fio2',30),pf=fio2? pao2 / (fio2/100):0;
        }
        if(tool==='oxygen'){
          const pao2=parseFloat(document.getElementById('val-pao2')?.innerText||'90')||90,fio2=studioRead('fio2',30),pf=fio2?pao2/(fio2/100):0,band=pf<100?'Severely impaired':pf<200?'Moderately impaired':pf<300?'Reduced':'Relatively preserved'; studioSet('Oxygenation Lab',`<div class='flex items-center justify-between rounded-2xl bg-black/20 border border-white/5 p-5'><div><div class='text-[9px] uppercase tracking-widest text-slate-500'>PaO₂ / FiO₂</div><div class='text-4xl font-black text-emerald-300 mt-1'>${pf.toFixed(0)}</div></div><div class='text-right'><div class='text-[9px] uppercase tracking-widest text-slate-500'>Interpretation</div><div class='text-white font-bold mt-1'>${band}</div></div></div><div class='mt-3 text-xs text-slate-500'>PaO₂ ${pao2.toFixed(0)} mmHg at FiO₂ ${fio2.toFixed(0)}%.</div>`,'OXYGENATION')
        }
        if(tool==='waveform'){closeAdvancedTools();switchWorkspaceTab('analytics');document.getElementById('section-analytics')?.scrollIntoView({behavior:'smooth',block:'start'});}
        if(tool==='compare'){closeAdvancedTools();openLyraHub();setTimeout(()=>{const e=document.getElementById('lyra-console');if(e){e.value='compare COPD vs ARDS';submitLyraText()}},150)}
        if(tool==='case'){closeAdvancedTools();openLyraHub();setTimeout(()=>{const e=document.getElementById('lyra-console');if(e){e.value='new case';submitLyraText()}},150)}
        if(tool==='record'){closeAdvancedTools();document.getElementById('notes-modal')?.classList.remove('hidden')}
        if(tool==='ledger'){window.location.href='/api/nexus/export?format=csv'}
        if(tool==='protocols'){closeAdvancedTools();switchWorkspaceTab('protocols');document.getElementById('section-protocols')?.scrollIntoView({behavior:'smooth',block:'start'})}
      }
      function openAdvancedTools(){const e=document.getElementById('advanced-tools');if(e){e.classList.remove('hidden');e.classList.add('flex')}}
      function closeAdvancedTools(){const e=document.getElementById('advanced-tools');if(e){e.classList.add('hidden');e.classList.remove('flex')}}
      function openLyraHub(){const h=document.getElementById('lyra-hub');if(h){h.classList.remove('hidden');h.classList.add('flex')}renderLyraHub();setTimeout(()=>document.getElementById('lyra-console')?.focus(),120)}
      function closeLyraHub(){const h=document.getElementById('lyra-hub');if(h){h.classList.add('hidden');h.classList.remove('flex')}if(lyraActive)toggleLyra()}
      function renderLyraHub(){const reply=document.getElementById('lyra-siri-reply');if(reply)reply.innerText=LYRA.lastReply||'Ask for a pathology, telemetry, risk, a comparison, or a learning case.';const mode=document.getElementById('lyra-mode');if(mode)mode.innerText=lyraActive?'Listening…':'Ready when you are';const orb=document.getElementById('lyra-siri-orb');if(orb)orb.classList.toggle('listening',!!lyraActive)}
      function lyraSetStatus(msg,tone='normal'){const e=document.getElementById('lyra-status');if(e)e.innerText=msg;LYRA.lastReply=msg;const orb=document.getElementById('lyra-siri-orb');if(orb)orb.classList.toggle('listening',tone==='busy'||lyraActive);renderLyraHub()}
      function lyraSpeak(text,lang){if(LYRA.voiceOut&&'speechSynthesis'in window){window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text);u.lang=lang==='es'?'es-ES':lang==='fr'?'fr-FR':'en-US';u.pitch=.96;u.rate=.96;window.speechSynthesis.speak(u)}}
      document.addEventListener('keydown',e=>{if(e.key==='Escape'){closeLyraHub();closeAdvancedTools();document.getElementById('studio-result')?.classList.add('hidden')}if((e.ctrlKey||e.metaKey)&&e.shiftKey&&e.key.toLowerCase()==='l'){e.preventDefault();openLyraHub();toggleLyra()}});
    </script>
    <!-- NLP CLINICAL RECORD ANALYZER MODAL -->
    <div id="notes-modal" class="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-md hidden p-4">
        <div class="glass-panel p-8 rounded-3xl max-w-lg w-full space-y-4 border border-white/10">
            <h3 class="text-lg font-black text-white uppercase">Clinical Record Synchronizer</h3>
            <p class="text-xs text-slate-300">Use fictional or fully de-identified educational notes only. Do not enter identifiable patient information. The tool maps text to simplified simulation presets:</p>
            <textarea id="patient_record_input" rows="6" class="w-full glass-input p-4 rounded-xl text-xs font-mono" placeholder="Enter clinical text here..."></textarea>
            <div class="flex space-x-3 pt-2">
                <button onclick="processClinicalNotes()" class="flex-1 py-3 rounded-xl bg-cyan-600 hover:bg-cyan-500 transition font-bold text-white text-xs uppercase tracking-wider glow-cyan">Process Record</button>
                <button onclick="document.getElementById('notes-modal').classList.add('hidden')" class="px-5 py-3 rounded-xl bg-slate-800 hover:bg-slate-700 transition font-bold text-slate-300 text-xs uppercase">Cancel</button>
            </div>
        </div>
    </div>

    <!-- CHART.JS TELEMETRY RENDERING -->
    <script>
        const rawWaveform = {{ result.waveform_data | safe }};
        const ctx = document.getElementById('waveformChart').getContext('2d');
        
        new Chart(ctx, {
            type: 'line',
            data: {
                labels: rawWaveform.t,
                datasets: [
                    { label: 'Pressure (cmH2O)', data: rawWaveform.p, borderColor: '#22d3ee', backgroundColor: 'rgba(34,211,238,0.05)', borderWidth: 2, tension: 0.3, fill: true, yAxisID: 'y' },
                    { label: 'Volume (mL)', data: rawWaveform.v, borderColor: '#34d399', borderWidth: 2, tension: 0.3, yAxisID: 'y1' }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#94a3b8', font: { family: 'JetBrains Mono', size: 10 } } },
                    y: { type: 'linear', display: true, position: 'left', grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#22d3ee', font: { family: 'JetBrains Mono', size: 10 } } },
                    y1: { type: 'linear', display: true, position: 'right', grid: { drawOnChartArea: false }, ticks: { color: '#34d399', font: { family: 'JetBrains Mono', size: 10 } } }
                },
                plugins: { legend: { labels: { color: '#f8fafc', font: { family: 'Outfit', size: 11 } } } }
            }
        });
    </script>
</body>
"""

# ==========================================
# 4. FLASK ROUTING CONTROLLER
# ==========================================

@app.route("/", methods=["GET"])
def index():
    if "user_id" in session:
        return redirect(url_for("aegis_workspace"))
    return render_template_string(AEGIS_HTML, login=True)

@app.route("/login", methods=["POST"])
def login():
    username = request.form.get("username")
    password = request.form.get("password")
    
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, password FROM users WHERE username = ?", (username,))
    row = c.fetchone()
    conn.close()
    
    if row and check_password_hash(row[1], password):
        session["user_id"] = row[0]
        session["username"] = username
        return redirect(url_for("aegis_workspace"))
    
    flash("Invalid credentials")
    return redirect(url_for("index"))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/settings", methods=["GET", "POST"])
def settings():
    if "user_id" not in session:
        return redirect(url_for("index"))
        
    if request.method == "POST":
        new_username = request.form.get("new_username")
        new_password = request.form.get("new_password")
        
        if new_username or new_password:
            conn = sqlite3.connect(DB_NAME)
            c = conn.cursor()
            if new_username:
                try:
                    c.execute("UPDATE users SET username = ? WHERE id = ?", (new_username, session["user_id"]))
                    session["username"] = new_username
                except Exception:
                    pass
            if new_password:
                hashed = generate_password_hash(new_password)
                c.execute("UPDATE users SET password = ? WHERE id = ?", (hashed, session["user_id"]))
            conn.commit()
            conn.close()
        return redirect(url_for("aegis_workspace"))
        
    return render_template_string(SETTINGS_HTML)

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("index"))
        
    preset_id = request.form.get("preset_id", "healthy")
    custom_desc = request.form.get("custom_desc", "")
    custom_cond = request.form.get("custom_cond", "")
    custom_plan_str = request.form.get("custom_plan_str", "")
    
    inputs = {
        'vt_input': RespiratoryEngine.safe_float(request.form.get('vt_input'), 500),
        'rr': RespiratoryEngine.safe_float(request.form.get('rr'), 14),
        'pip': RespiratoryEngine.safe_float(request.form.get('pip'), 20),
        'pplat': RespiratoryEngine.safe_float(request.form.get('pplat'), 14),
        'peep': RespiratoryEngine.safe_float(request.form.get('peep'), 5),
        'peak_flow': RespiratoryEngine.safe_float(request.form.get('peak_flow'), 60),
        'fio2': RespiratoryEngine.safe_float(request.form.get('fio2'), 30),
        'ie_ratio': RespiratoryEngine.safe_float(request.form.get('ie_ratio'), 2.0),
        'cao2': RespiratoryEngine.safe_float(request.form.get('cao2'), 19.8),
        'cvo2': RespiratoryEngine.safe_float(request.form.get('cvo2'), 14.8),
        'cco2': RespiratoryEngine.safe_float(request.form.get('cco2'), 20.4),
        'peco2': RespiratoryEngine.safe_float(request.form.get('peco2'), 28),
        'vco2': RespiratoryEngine.safe_float(request.form.get('vco2'), 200),
        'hco3_input': RespiratoryEngine.safe_float(request.form.get('hco3_input'), 24)
    }
    
    result = RespiratoryEngine.calculate_simulation(inputs, preset_id, custom_desc, custom_cond, custom_plan_str)
    if request.method == 'POST':
        _save_simulation(result, inputs)
        _audit('SIMULATION_RUN', json.dumps({'preset_id': preset_id, 'condition': result.get('ai_condition')}))
    return render_template_string(DASHBOARD_HTML, result=result, DISEASE_PROFILES=DISEASE_PROFILES, scenarios=NEXUS3_SCENARIOS)


# ==========================================
# 5. NEXT-GENERATION COMMAND CENTER
# ==========================================
ADVANCED_COMMAND_CENTER = r"""
<section id="advanced-command-center" class="space-y-6 mt-8">
  <div class="glass-panel rounded-3xl p-6 border border-cyan-400/20 overflow-hidden relative">
    <div class="absolute -right-20 -top-20 w-56 h-56 rounded-full bg-cyan-500/10 blur-3xl"></div>
    <div class="relative flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
      <div>
        <div class="flex items-center gap-3"><span class="px-2 py-1 rounded-md bg-cyan-400/10 border border-cyan-400/20 text-cyan-300 text-[9px] font-bold uppercase tracking-widest">NEXUS v2</span><span id="nexus-status" class="text-[10px] text-emerald-400 font-mono">● ONLINE</span></div>
        <h2 class="text-2xl font-black mt-2">Advanced Command Center</h2>
        <p class="text-xs text-slate-400 mt-1 max-w-2xl">Longitudinal simulation history, safety scoring, live trend analytics, and export tools layered on top of the original AEROLUNG engine.</p>
      </div>
      <div class="flex flex-wrap gap-2"><button onclick="refreshNexus()" class="px-4 py-2.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-bold uppercase tracking-wider">↻ Refresh</button><button onclick="exportNexus('json')" class="px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-white/10 text-xs font-bold uppercase tracking-wider">Export JSON</button><button onclick="exportNexus('csv')" class="px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-white/10 text-xs font-bold uppercase tracking-wider">Export CSV</button></div>
    </div>
  </div>
  <div class="grid grid-cols-2 lg:grid-cols-5 gap-4">
    <div class="glass-panel p-5 rounded-2xl"><span class="text-[9px] uppercase tracking-widest text-slate-500">Simulations</span><div id="nx-total" class="text-2xl font-black font-mono mt-1">—</div></div>
    <div class="glass-panel p-5 rounded-2xl"><span class="text-[9px] uppercase tracking-widest text-slate-500">Avg Compliance</span><div id="nx-compliance" class="text-2xl font-black font-mono mt-1 text-cyan-400">—</div></div>
    <div class="glass-panel p-5 rounded-2xl"><span class="text-[9px] uppercase tracking-widest text-slate-500">Avg P/F</span><div id="nx-pf" class="text-2xl font-black font-mono mt-1 text-amber-300">—</div></div>
    <div class="glass-panel p-5 rounded-2xl"><span class="text-[9px] uppercase tracking-widest text-slate-500">Safety Score</span><div id="nx-safety" class="text-2xl font-black font-mono mt-1 text-emerald-400">—</div></div>
    <div class="glass-panel p-5 rounded-2xl"><span class="text-[9px] uppercase tracking-widest text-slate-500">Current Risk</span><div id="nx-risk" class="text-2xl font-black font-mono mt-1 text-rose-300">—</div></div>
  </div>
  <div class="grid grid-cols-1 xl:grid-cols-3 gap-6">
    <div class="xl:col-span-2 glass-panel p-6 rounded-3xl"><div class="flex justify-between items-center mb-4"><div><h3 class="text-xs font-bold text-cyan-400 uppercase tracking-widest">Longitudinal Telemetry</h3><p class="text-[10px] text-slate-500 mt-1">Last 20 synchronized runs</p></div><select id="nx-chart-mode" onchange="refreshNexus()" class="glass-input rounded-lg px-3 py-2 text-[10px]"><option value="compliance">Compliance</option><option value="pao2">PaO2</option><option value="paco2">PaCO2</option><option value="shunt">Shunt</option><option value="vd_vt">Dead Space</option></select></div><div class="h-[320px]"><canvas id="nexusTrendChart"></canvas></div></div>
    <div class="glass-panel p-6 rounded-3xl"><h3 class="text-xs font-bold text-purple-400 uppercase tracking-widest mb-4">Current Safety Matrix</h3><div class="space-y-3 text-xs"><div class="flex justify-between p-3 rounded-xl bg-black/30 border border-white/5"><span>Pplat</span><b id="nx-pplat">—</b></div><div class="flex justify-between p-3 rounded-xl bg-black/30 border border-white/5"><span>Driving Pressure</span><b id="nx-driving">—</b></div><div class="flex justify-between p-3 rounded-xl bg-black/30 border border-white/5"><span>FiO₂</span><b id="nx-fio2">—</b></div><div class="flex justify-between p-3 rounded-xl bg-black/30 border border-white/5"><span>PaO₂/FiO₂</span><b id="nx-current-pf">—</b></div><div class="flex justify-between p-3 rounded-xl bg-black/30 border border-white/5"><span>pH</span><b id="nx-ph">—</b></div></div><div id="nx-alerts" class="mt-4 space-y-2"></div><p class="text-[9px] text-slate-500 mt-4 leading-relaxed">Decision-support visualization only. It does not replace bedside assessment, local protocols, or specialist judgment.</p></div>
  </div>
  <div class="glass-panel rounded-3xl p-6"><div class="flex flex-col md:flex-row md:items-center md:justify-between gap-3 mb-4"><div><h3 class="text-xs font-bold text-emerald-400 uppercase tracking-widest">Simulation Ledger</h3><p class="text-[10px] text-slate-500 mt-1">Persistent audit trail for your account</p></div><input id="nx-search" oninput="filterNexusHistory()" placeholder="Search pathology or status…" class="glass-input rounded-xl px-4 py-2 text-xs w-full md:w-72"></div><div class="overflow-x-auto"><table class="w-full text-left text-[10px] font-mono"><thead><tr class="text-slate-500 uppercase border-b border-white/10"><th class="py-3">Time</th><th>Pathology</th><th>Compliance</th><th>PaO₂</th><th>PaCO₂</th><th>P/F</th><th>Shunt</th><th>pH</th></tr></thead><tbody id="nx-history-body"><tr><td colspan="8" class="py-8 text-center text-slate-500">Loading ledger…</td></tr></tbody></table></div></div>
</section>
<script>
let nexusHistory=[]; let nexusChart=null;
async function nexusFetch(url){const r=await fetch(url,{headers:{'X-Requested-With':'XMLHttpRequest'}});if(!r.ok)throw new Error('Request failed');return r.json();}
function nexusNum(v,d=0){const n=parseFloat(v);return Number.isFinite(n)?n:d;}
function currentNexusRisk(){const pao2=nexusNum(document.getElementById('val-pao2')?.innerText,90),fio2=nexusNum(document.getElementById('fio2')?.value,30),peep=nexusNum(document.getElementById('peep')?.value,5),pplat=nexusNum(document.getElementById('pplat')?.value,15),rr=nexusNum(document.getElementById('rr')?.value,14),pf=fio2>0?pao2/(fio2/100):0;let risk=0,alerts=[];if(pplat>30){risk+=35;alerts.push('Pplat > 30 cmH₂O');}if(pplat-peep>15){risk+=25;alerts.push('Driving pressure > 15 cmH₂O');}if(pf<100){risk+=30;alerts.push('Very low P/F ratio');}else if(pf<200){risk+=15;alerts.push('Reduced P/F ratio');}if(pao2<60){risk+=20;alerts.push('PaO₂ < 60 mmHg');}if(rr>30){risk+=10;alerts.push('High respiratory rate');}risk=Math.min(100,risk);document.getElementById('nx-risk').innerText=risk+'%';document.getElementById('nx-safety').innerText=(100-risk)+'%';document.getElementById('nx-pplat').innerText=pplat.toFixed(1)+' cmH₂O';document.getElementById('nx-driving').innerText=(pplat-peep).toFixed(1)+' cmH₂O';document.getElementById('nx-fio2').innerText=fio2.toFixed(0)+'%';document.getElementById('nx-current-pf').innerText=pf.toFixed(0);document.getElementById('nx-ph').innerText=document.querySelector('#section-analytics')?.innerText.match(/pH:\s*([0-9.]+)/)?.[1]||'—';document.getElementById('nx-alerts').innerHTML=alerts.length?alerts.map(x=>`<div class="px-3 py-2 rounded-lg bg-rose-950/40 border border-rose-500/20 text-rose-300">⚠ ${x}</div>`).join(''):'<div class="px-3 py-2 rounded-lg bg-emerald-950/40 border border-emerald-500/20 text-emerald-300">✓ No threshold alert detected</div>';}
function renderNexusHistory(){const q=(document.getElementById('nx-search')?.value||'').toLowerCase(),body=document.getElementById('nx-history-body'),rows=nexusHistory.filter(x=>(x.condition+' '+x.acid_base_status).toLowerCase().includes(q));body.innerHTML=rows.length?rows.map(x=>`<tr class="border-b border-white/5 hover:bg-white/[0.03]"><td class="py-3 text-slate-500">${new Date(x.created_at).toLocaleString()}</td><td class="text-white">${studioEsc(x.condition||x.preset_id)}</td><td>${nexusNum(x.compliance).toFixed(1)}</td><td>${nexusNum(x.pao2).toFixed(1)}</td><td>${nexusNum(x.paco2).toFixed(1)}</td><td>${x.fio2?(nexusNum(x.pao2)/(nexusNum(x.fio2)/100)).toFixed(0):'—'}</td><td>${nexusNum(x.shunt).toFixed(1)}%</td><td>${nexusNum(x.ph).toFixed(2)}</td></tr>`).join(''):'<tr><td colspan="8" class="py-8 text-center text-slate-500">No matching records.</td></tr>';}
function drawNexusChart(){const mode=document.getElementById('nx-chart-mode').value,labels=nexusHistory.slice().reverse().map(x=>new Date(x.created_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})),data=nexusHistory.slice().reverse().map(x=>nexusNum(x[mode])),ctx=document.getElementById('nexusTrendChart');if(!ctx)return;if(nexusChart)nexusChart.destroy();nexusChart=new Chart(ctx,{type:'line',data:{labels,datasets:[{label:mode.toUpperCase(),data,borderColor:'#22d3ee',backgroundColor:'rgba(34,211,238,.08)',borderWidth:2,tension:.35,fill:true}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{labels:{color:'#f8fafc'}}},scales:{x:{ticks:{color:'#64748b'},grid:{color:'rgba(255,255,255,.04)'}},y:{ticks:{color:'#94a3b8'},grid:{color:'rgba(255,255,255,.04)'}}}}});}
async function refreshNexus(){try{const d=await nexusFetch('/api/nexus/history');nexusHistory=d.history||[];const s=d.stats||{};document.getElementById('nx-total').innerText=s.total||0;document.getElementById('nx-compliance').innerText=s.avg_compliance!=null?Number(s.avg_compliance).toFixed(1):'—';document.getElementById('nx-pf').innerText=s.avg_pf!=null?Number(s.avg_pf).toFixed(0):'—';renderNexusHistory();drawNexusChart();currentNexusRisk();document.getElementById('nexus-status').innerText='● SYNCED';}catch(e){document.getElementById('nexus-status').innerText='● OFFLINE';console.error(e);}}
function filterNexusHistory(){renderNexusHistory();} function exportNexus(fmt){window.location.href='/api/nexus/export?format='+encodeURIComponent(fmt);}
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();document.getElementById('nx-search')?.focus();}if(e.key==='Escape')document.getElementById('notes-modal')?.classList.add('hidden');});
setTimeout(()=>{refreshNexus();currentNexusRisk();},300);setInterval(currentNexusRisk,5000);
setInterval(()=>{try{nexus3ClinicalLens();}catch(e){}},1000);
</script>
"""
DASHBOARD_HTML = DASHBOARD_HTML.replace('    </main>\n\n    <!-- NLP CLINICAL RECORD ANALYZER MODAL -->', ADVANCED_COMMAND_CENTER + '\n    </main>\n\n    <!-- NLP CLINICAL RECORD ANALYZER MODAL -->')

# Additive Lyra interface; existing dashboard markup remains unchanged.
# ==========================================
# LYRA ULTIMATE ADDITIVE MODULE
# Keeps the existing AeroLung code and adds optional AI chat + hands-free voice.
# ==========================================
LYRA_MODEL = os.environ.get("LYRA_MODEL", "gpt-4.1-mini")
LYRA_ENDPOINT = os.environ.get("LYRA_API_ENDPOINT", "https://api.openai.com/v1/responses")

def _lyra_local_explanation(safe_context):
    """Explain the currently supplied simulator values using deterministic local logic."""
    labels = {
        "vt": ("Tidal volume", "gas volume delivered with each breath", "mL"),
        "rr": ("Respiratory rate", "number of breaths per minute", "/min"),
        "pip": ("Peak inspiratory pressure", "maximum airway pressure during inspiration", "cmH2O"),
        "pplat": ("Plateau pressure", "approximation of alveolar pressure during an inspiratory pause", "cmH2O"),
        "peep": ("PEEP", "pressure maintained at end-expiration to help prevent alveolar collapse", "cmH2O"),
        "fio2": ("FiO2", "inspired oxygen concentration", "%"),
        "pao2": ("PaO2", "arterial oxygen partial pressure", "mmHg"),
        "paco2": ("PaCO2", "arterial carbon-dioxide partial pressure", "mmHg"),
        "ph": ("pH", "measure of acidity or alkalinity", ""),
        "compliance": ("Compliance", "change in volume per change in pressure; lower values indicate a stiffer respiratory system", "mL/cmH2O"),
        "resistance": ("Airway resistance", "opposition to airflow; higher values mean more pressure is needed to move gas", "cmH2O/L/s"),
        "shunt": ("Shunt", "modeled fraction of blood that is not adequately oxygenated", "%"),
        "vd_vt": ("Dead-space fraction", "modeled fraction of tidal volume that does not participate effectively in gas exchange", ""),
        "minute_vent": ("Minute ventilation", "total volume moved in and out of the lungs each minute", "L/min"),
    }
    metrics = safe_context.get("metrics") or {}
    if not metrics:
        return ("I can explain your simulator, but the page did not send readable numeric values. "
                "Check that a simulation is loaded and ask again. You can also ask about compliance, "
                "airway resistance, PEEP, plateau pressure, oxygenation, ventilation, ARDS, asthma or COPD.")
    lines = ["LOCAL SIMULATOR REVIEW", "Preset: " + str(safe_context.get("preset") or "not selected")]
    for key, value in metrics.items():
        label, meaning, unit = labels.get(key, (key.replace("_", " ").title(), "", ""))
        display = f"{value:g}" if isinstance(value, (int, float)) else str(value)
        lines.append(f"• {label}: {display}{(' ' + unit) if unit else ''} — {meaning}.")
    m = metrics
    if isinstance(m.get("pplat"), (int, float)) and isinstance(m.get("peep"), (int, float)):
        dp = m["pplat"] - m["peep"]
        lines.append(f"• Driving pressure (Pplat − PEEP): {dp:.1f} cmH2O. Interpret alongside the clinical/simulation context; it is not a stand-alone target.")
    if isinstance(m.get("pao2"), (int, float)) and isinstance(m.get("fio2"), (int, float)) and m["fio2"] > 0:
        fio2_fraction = m["fio2"] / 100 if m["fio2"] > 1 else m["fio2"]
        pf = m["pao2"] / fio2_fraction
        lines.append(f"• Approximate PaO2/FiO2 ratio: {pf:.0f} mmHg (using FiO2 as a fraction). This is an oxygenation descriptor, not a diagnosis by itself.")
    if isinstance(m.get("vt"), (int, float)) and isinstance(m.get("rr"), (int, float)):
        mv = m["vt"] * m["rr"] / 1000
        lines.append(f"• Calculated minute ventilation from VT × RR: {mv:.2f} L/min.")
    if isinstance(m.get("pip"), (int, float)) and isinstance(m.get("pplat"), (int, float)):
        gap = m["pip"] - m["pplat"]
        lines.append(f"• PIP − plateau pressure: {gap:.1f} cmH2O. A larger gap can suggest a greater resistive component in this simplified model.")
    lines.append("Educational interpretation: assess values together, trends and waveforms. These are simulated values, not validated measurements or patient-specific treatment advice.")
    return "\n".join(lines)


def _lyra_local_reply(message, safe_context):
    """Offline respiratory-medicine knowledge helper; no external API or billing required."""
    q = (message or "").lower().strip()
    if "research lab" in q or "parameter sweep" in q:
        return "RESEARCH LAB • SYNTHETIC DATA\nSelect one independent variable, set its range, import a mechanics baseline if desired, and run a deterministic parameter sweep. Explore peak pressure, intrinsic PEEP, time constant, tidal volume or minute ventilation. Export CSV, JSON or a text summary. These are synthetic model outputs, not clinical evidence."
    if "examination academy" in q or "osce" in q or "question bank" in q:
        return "EXAMINATION ACADEMY\nChoose a respiratory topic and difficulty, then use practice or timed mode. Practice gives immediate explanations; timed mode reveals answers after submission. OSCE stations provide self-assessment checklists. Results are saved in this browser."
    if any(x in q for x in ("help", "commands", "what can you do", "capabilities")):
        return ("LYRA CORE • LOCAL MODE\nI can explain current simulator values; teach respiratory mechanics; "
                "explain compliance, resistance, PEEP, plateau and driving pressure; discuss oxygenation, "
                "ventilation, ABGs, asthma, COPD and ARDS; and help with basic simulator commands. "
                "Try: ‘Explain my current values’, ‘What is compliance?’, ‘Explain PEEP’, ‘What is the P/F ratio?’, or ‘Explain respiratory acidosis’. "
                "Open-ended questions can use the optional Gemini connection when its key and quota are available.")
    if any(x in q for x in ("explain my current", "current values", "my values", "explain values", "interpret values", "simulator values", "summarize values")):
        return _lyra_local_explanation(safe_context)

    if "virtual icu" in q:
        return "VIRTUAL ICU — EDUCATIONAL CASES\nReview the fictional patient, monitor, investigations and trends. Select the best interpretation, receive feedback, advance to the next scripted stage, and review your score. Monitor changes are scripted for teaching, not predicted treatment responses."
    if "respiratory disease library" in q or "pathology atlas" in q or "lung anatomy laboratory" in q:
        disease_atlas = {'normal': ('Normal respiratory system', 'Normal', 'Patent airways, thin septa and perfused alveoli.', 'Balanced ventilation and perfusion.'), 'asthma': ('Asthma / bronchospasm', 'Airways', 'Smooth muscle contraction, mucosal edema and mucus narrow the conducting airways.', 'Variable low V/Q; alveoli are not usually destroyed.'), 'emphysema': ('COPD / emphysema', 'Alveolar walls', 'Loss of alveolar septa and elastic recoil; enlarged airspaces.', 'Reduced exchange area and heterogeneous V/Q.'), 'ards': ('Severe ARDS', 'Alveolar barrier', 'Diffuse permeability injury, protein-rich edema and collapse.', 'Intrapulmonary shunt can be prominent.'), 'mild_ards': ('Mild ARDS', 'Alveolar barrier', 'Patchy permeability edema and reduced aeration.', 'Low V/Q and shunt.'), 'ards_mod': ('Moderate ARDS', 'Alveolar barrier', 'More extensive edema and loss of aerated lung.', 'Increasing shunt and heterogeneous aeration.'), 'fibrosis': ('Pulmonary fibrosis', 'Interstitium', 'Interstitial collagen deposition and architectural distortion.', 'Diffusion limitation and V/Q mismatch.'), 'pe': ('Pulmonary embolism', 'Pulmonary circulation', 'Embolic obstruction of pulmonary arterial flow; alveoli can remain ventilated.', 'High V/Q and increased alveolar dead space.'), 'pneumonia': ('Lobar pneumonia', 'Alveolar spaces', 'Inflammatory exudate fills alveoli in a focal region.', 'Low V/Q and shunt.'), 'neuro': ('Neuromuscular pump failure', 'Ventilatory pump', 'Weak respiratory muscles limit ventilation; lung tissue may be initially normal.', 'Hypoventilation and CO₂ retention.'), 'obesity': ('Obesity hypoventilation syndrome', 'Chest wall / pump', 'Chest wall load and impaired ventilatory drive; reduced resting lung volume.', 'Hypoventilation and possible basal low V/Q.'), 'pneumothorax': ('Tension pneumothorax', 'Pleural space', 'Pressurized pleural gas compresses lung and impairs venous return.', 'Reduced regional ventilation; obstructive shock risk.'), 'edema': ('Cardiogenic pulmonary edema', 'Alveolar barrier', 'Elevated hydrostatic pressure causes interstitial and alveolar fluid accumulation.', 'Low V/Q and shunt.'), 'cf': ('Cystic fibrosis', 'Airways', 'Dehydrated secretions, mucus obstruction and chronic infection.', 'Heterogeneous V/Q and obstruction.'), 'kypho': ('Kyphoscoliosis', 'Chest wall', 'Thoracic deformation limits chest wall expansion; parenchyma may be relatively preserved.', 'Hypoventilation in advanced disease.'), 'bronch': ('Bronchiectasis', 'Airways', 'Irreversibly dilated bronchi with retained secretions and inflammation.', 'Heterogeneous ventilation and perfusion.'), 'atelectasis': ('Lobar atelectasis', 'Alveolar spaces', 'Loss of aerated lung volume with collapsed alveoli.', 'Perfusion of poorly ventilated units causes shunt.'), 'flail': ('Flail chest', 'Chest wall', 'Unstable chest wall segment and pain impair ventilation; contusion may coexist.', 'Hypoventilation or regional low V/Q.'), 'p_htn': ('Pulmonary hypertension', 'Pulmonary circulation', 'Elevated pulmonary vascular resistance and right ventricular load; alveoli need not be abnormal.', 'Perfusion abnormalities vary with the cause.'), 'co_poison': ('Carbon monoxide toxicity', 'Blood / hemoglobin', 'CO binding reduces oxygen-carrying capacity and oxygen release; alveoli may be normal.', 'PaO₂ may remain normal; conventional pulse oximetry can be misleading.'), 'chronic_bronchitis': ('Chronic bronchitis', 'Airways', 'Mucus hypersecretion and airway inflammation.', 'Low V/Q from mucus obstruction.'), 'effusion': ('Pleural effusion', 'Pleural space', 'Pleural fluid can compress dependent lung.', 'Regional low V/Q or shunt.'), 'aspiration': ('Aspiration pneumonitis', 'Alveolar spaces', 'Chemical injury and inflammatory alveolar filling after aspiration.', 'Regional low V/Q and shunt.'), 'tb': ('Pulmonary tuberculosis', 'Parenchyma', 'Granulomatous inflammation; cavitation may occur.', 'Variable gas-exchange impairment depending on extent.'), 'cancer': ('Lung cancer', 'Parenchyma / airways', 'A focal mass may obstruct a bronchus or invade adjacent structures.', 'Gas-exchange effect depends on site and stage.'), 'contusion': ('Pulmonary contusion', 'Alveolar barrier', 'Blunt injury produces hemorrhage and edema in lung tissue.', 'Low V/Q and shunt.'), 'custom': ('Custom / imported mechanics', 'Unspecified', 'No disease is inferred from mechanics alone.', 'Gas exchange is not calculated by this anatomy model.'), 'healthy': ('Normal respiratory system', 'Normal', 'Patent airways, thin septa and perfused alveoli.', 'Balanced ventilation and perfusion.'), 'copd': ('COPD / emphysema', 'Alveolar walls', 'Loss of alveolar septa and elastic recoil; enlarged airspaces.', 'Reduced exchange area and heterogeneous V/Q.')}
        for key in sorted(disease_atlas, key=len, reverse=True):
            if q.endswith(" " + key):
                name, region, finding, exchange = disease_atlas[key]
                return f"{name} — EDUCATIONAL DISEASE REFERENCE\nPrimary site: {region}.\n{finding}\nGas exchange: {exchange}\nThis is educational, not diagnostic."
    if any(x in q for x in ("lung anatomy lab", "alveolar micro", "lung lobes", "3d lung")):
        intro = ("RESPIRATORY DISEASE LIBRARY • EDUCATIONAL MODEL\nThe anatomical right lung has three lobes; the left has two. The trachea divides into main bronchi, then lobar and smaller airways. Alveoli are the principal sites of gas exchange. The disease library explains pathology and uses a passive mechanics model, not measured human anatomy. ")
        explanations = {"asthma": "Asthma increases airway resistance through variable airflow obstruction; alveolar septa are generally retained.", "emphysema": "Emphysema destroys alveolar walls and reduces elastic recoil; airspaces become enlarged.", "ards": "ARDS involves inflammatory injury, edema and heterogeneous aeration; the simplified model represents reduced compliance, not shunt or recruitment.", "fibrosis": "Pulmonary fibrosis involves interstitial scarring and reduced compliance; interstitial septa may be thickened."}
        return intro + next((v for k, v in explanations.items() if k in q), "Review condition descriptions and compare phenotype presets or import Mechanics Lab settings. This is not diagnostic.")
    knowledge = [
        (("time constant", "time constants", "expiratory time constant"), "RESPIRATORY TIME CONSTANT\nTau = resistance × compliance (with compliance in L/cmH2O). In a passive linear compartment, one time constant allows about 63% of the volume change; three allow about 95%, and five about 99%. A short expiratory time relative to tau can leave residual volume and intrinsic PEEP. Open the Mechanics Lab and compare high resistance with low compliance to see the difference. This is a simplified educational model."),
        (("pressure volume loop", "pressure-volume loop", "flow volume loop", "flow-volume loop", "flow-time waveform", "flow time waveform"), "WAVEFORM LEARNING\nThe Mechanics Lab displays model-generated pressure, flow and relative volume over time plus pressure-volume and flow-volume loops. Inspiratory flow is positive and expiratory flow is negative. A failure of expiratory flow to approach zero before the next breath can suggest incomplete emptying in this model. Loop shape depends on the selected mode and mechanics; a simplified model cannot establish a clinical diagnosis."),
        (("compliance", "stiff lung", "lung stiffness"), "RESPIRATORY COMPLIANCE\nCompliance describes how easily the respiratory system expands: C = change in volume / change in pressure. Low compliance means a stiffer system and generally requires more pressure for a given volume. Causes discussed in teaching include ARDS, pulmonary edema, atelectasis and pulmonary fibrosis. High compliance can occur with loss of elastic recoil, as in emphysema. Interpret static/dynamic compliance according to the measurement method."),
        (("resistance", "airway resistance", "bronchospasm"), "AIRWAY RESISTANCE\nAirway resistance is opposition to airflow. It rises with bronchoconstriction, secretions, airway narrowing or a kinked/obstructed tube. In a simplified ventilator interpretation, increased resistive pressure can widen the difference between peak inspiratory pressure and plateau pressure. Compare waveforms and exclude equipment causes in real clinical settings."),
        (("peep", "positive end expiratory"), "PEEP\nPositive end-expiratory pressure is pressure maintained at end-expiration. It can help keep recruitable alveoli open and improve oxygenation, but excessive PEEP may overdistend lung units or impair venous return. Effects depend on recruitability, lung mechanics and hemodynamics; no single value is universally appropriate."),
        (("plateau", "pplat", "driving pressure"), "PLATEAU & DRIVING PRESSURE\nPlateau pressure is measured during an inspiratory hold when flow is zero and, under suitable conditions, approximates alveolar pressure. Driving pressure is plateau pressure minus total PEEP. It reflects the pressure change associated with delivering tidal volume across the respiratory system. The simulator's calculation is educational and should not be treated as a patient-specific target."),
        (("fio2", "pao2", "pf ratio", "p/f ratio", "oxygenation"), "OXYGENATION & P/F RATIO\nFiO2 is the fraction of inspired oxygen; PaO2 is arterial oxygen partial pressure. P/F ratio = PaO2 / FiO2 expressed as a fraction (for example, 80 mmHg / 0.40 = 200 mmHg). It describes oxygenation impairment, but interpretation depends on clinical context and the criteria being applied. Ensure FiO2 is entered consistently as percent or fraction."),
        (("paco2", "co2", "ventilation", "minute ventilation", "alveolar ventilation"), "VENTILATION & CO2\nPaCO2 is strongly related to alveolar ventilation relative to CO2 production. In a simplified steady-state model, increasing effective alveolar ventilation tends to lower PaCO2; decreasing it tends to raise PaCO2. Minute ventilation is VT × RR, but dead space means minute ventilation is not the same as alveolar ventilation."),
        (("abg", "acid base", "acidosis", "alkalosis", "ph"), "ABG APPROACH\nStart with pH: below 7.35 indicates acidemia and above 7.45 indicates alkalemia (reference ranges vary by lab). Then assess PaCO2 and bicarbonate to identify the primary respiratory or metabolic process, and check whether compensation is appropriate. Finally assess oxygenation and clinical context. A single simulator value cannot establish a real patient's diagnosis."),
        (("asthma", "copd", "obstructive"), "OBSTRUCTIVE PHYSIOLOGY: ASTHMA & COPD\nAirflow obstruction increases expiratory resistance and can prolong lung emptying. If expiration is incomplete before the next breath, air trapping and intrinsic PEEP (auto-PEEP) may develop. Flow-time waveform: expiratory flow may fail to return to zero before the next inspiration. Asthma is typically variable/reversible; COPD includes persistent airflow limitation and may involve emphysema and/or chronic bronchitis."),
        (("ards", "acute respiratory distress"), "ARDS & RESTRICTIVE PHYSIOLOGY\nARDS is an acute diffuse inflammatory lung injury associated with increased permeability, pulmonary edema and reduced aerated lung volume, often producing reduced compliance and impaired oxygenation. Ventilator teaching commonly emphasizes lung-protective principles, careful pressure/volume assessment and individualized PEEP; this assistant does not provide patient-specific ventilator orders."),
        (("dead space", "vd/vt", "deadspace"), "DEAD SPACE\nDead space is ventilation that does not effectively participate in CO2 exchange. Anatomic dead space is conducting airways; alveolar dead space is ventilated but poorly perfused alveoli. Increased dead-space fraction can reduce ventilatory efficiency and increase the ventilation needed to eliminate CO2."),
        (("shunt",), "SHUNT\nA shunt is perfusion of lung regions that receive little or no ventilation, creating venous admixture. Supplemental oxygen may have limited effect when a substantial true shunt is present. Distinguish shunt from low V/Q mismatch; this simplified simulator's shunt value is a modeled educational parameter."),
        (("tidal volume", "vt"), "TIDAL VOLUME\nTidal volume is the volume delivered or inspired with each breath. Its interpretation depends on predicted body weight, respiratory-system mechanics, dead space and the clinical context. In this educational tool, use VT together with pressure, compliance and gas-exchange variables rather than in isolation."),
    ]
    for triggers, answer in knowledge:
        if any(t in q for t in triggers):
            return answer
    return ("LYRA CORE • LOCAL MODE\nI can answer a growing set of respiratory-medicine topics without API billing. "
            "Try asking about compliance, airway resistance, PEEP, plateau pressure, driving pressure, "
            "P/F ratio, PaCO2, ABG interpretation, asthma, COPD, ARDS, dead space or shunt. "
            "For broader open-ended questions, configure GEMINI_API_KEY in Render; if the API is unavailable, I will keep using local explanations.")


@app.route("/api/lyra/status")
def lyra_api_status():
    if not _login_required(): return {"error":"authentication_required"},401
    keys = _lyra_keys()
    return {"ok":True,"ai_enabled":any(keys.values()),"providers":{k:bool(v) for k,v in keys.items()},"model":LYRA_MODEL,"provider":"Configured cloud provider (not yet tested)","default_provider":_lyra_default_provider(keys),"gemini_model":os.environ.get("GEMINI_MODEL","gemini-3.5-flash-lite")}

@app.route("/api/lyra/chat", methods=["POST"])
def lyra_api_chat():
    if not _login_required(): return {"error":"authentication_required"},401
    data=request.get_json(silent=True) or {}
    if not isinstance(data,dict): return {"error":"invalid_request"},400
    message=str(data.get("message") or "").strip()
    if not message:return {"error":"empty_message"},400
    if len(message)>4000:return {"error":"message_too_long"},413
    context=data.get("context") if isinstance(data.get("context"),dict) else {}
    metrics=context.get("metrics") if isinstance(context.get("metrics"),dict) else {}
    allowed={"vt","rr","pip","pplat","peep","fio2","pao2","paco2","ph","compliance","resistance","shunt","vd_vt","minute_vent"}
    safe_context={"preset":str(context.get("preset") or "not selected")[:80],"metrics":{k:v for k,v in metrics.items() if k in allowed and type(v) in (int,float) and math.isfinite(v) and abs(v)<1e7}}
    history=data.get("history") if isinstance(data.get("history"),list) else []
    turns=[{"role":i["role"],"content":i["content"][:2500]} for i in history[-12:] if isinstance(i,dict) and i.get("role") in ("user","assistant") and isinstance(i.get("content"),str)]
    if turns and turns[-1]=={"role":"user","content":message[:2500]}:turns.pop()
    style=data.get("style") if data.get("style") in ("brief","deep","quiz") else "deep"
    def local(notice=None):
        result={"ok":True,"mode":"local_fallback" if notice else "local","reply":_lyra_v2_local(message,safe_context,turns,style)}
        if notice:result["notice"]=notice
        return result
    keys=_lyra_keys(); choice=data.get("provider")
    if data.get("local_only") is True or choice=="local":return local()
    # Explicit provider selection prevents silently sending prompts to a different company.
    provider=choice if choice in ("gemini","groq","openai") else _lyra_default_provider(keys)
    if provider=="local":return local()
    if provider not in keys or not keys[provider]:return local("Selected provider is disabled or its key is missing. Local tutor used.")
    now=_time2.monotonic(); uid=str(session.get("user_id"))
    with _LYRA_LOCK:
        if _LYRA_COOLDOWN.get(provider,0)>now:return local("Provider temporarily unavailable; local tutor used. Try cloud mode again later.")
        if now-_LYRA_LAST.get(uid,-100)>0 and now-_LYRA_LAST.get(uid,-100)<2:return local("Please space cloud requests at least two seconds apart; local tutor used.")
        if len(_LYRA_LAST)>2000:_LYRA_LAST.clear()
        _LYRA_LAST[uid]=now
    instruction=("You are Lyra, a medical education tutor for AEGIS and AeroLung. Answer the actual question, use previous turns, and avoid generic filler. "
        "Explain mechanisms and clinical reasoning for medical students. Use concise Markdown headings and bullets where helpful. "
        "Do not fabricate citations or claim live literature access. State uncertainty; distinguish educational simulated data from real patients. "
        "Never request identifiable patient information, diagnose a real patient or provide patient-specific treatment orders. For urgent real symptoms advise immediate medical assessment. "
        "Use only numeric simulator values actually supplied; if absent, say so. Style: "+{"brief":"concise answer","deep":"structured explanation with mechanism and clinical reasoning","quiz":"Socratic active recall; ask one question at a time and wait for the answer"}[style]+". Simulator context: "+json.dumps(safe_context))
    model={"openai":LYRA_MODEL,"groq":os.environ.get("GROQ_MODEL","openai/gpt-oss-120b"),"gemini":os.environ.get("GEMINI_MODEL","gemini-3.5-flash-lite").strip()}[provider]
    try:
        if provider=="openai":
            url=LYRA_ENDPOINT; payload={"model":model,"instructions":instruction,"input":turns+[{"role":"user","content":message}],"max_output_tokens":1600,"store":False}
        elif provider=="gemini":
            if not _re2.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}",model):
                return local("Invalid GEMINI_MODEL setting. Use a model ID from Google AI Studio.")
            url="https://generativelanguage.googleapis.com/v1beta/models/"+model+":generateContent"
            # Merge adjacent turns, and start with a user turn for Gemini's conversation format.
            contents=[]
            for turn in turns+[{"role":"user","content":message}]:
                role="model" if turn["role"]=="assistant" else "user"
                if not contents and role=="model":continue
                part={"text":turn["content"]}
                if contents and contents[-1]["role"]==role:contents[-1]["parts"].append(part)
                else:contents.append({"role":role,"parts":[part]})
            payload={"systemInstruction":{"parts":[{"text":instruction}]},"contents":contents,"generationConfig":{"maxOutputTokens":3072,"temperature":0.4}}
        else:
            url="https://api.groq.com/openai/v1/chat/completions";payload={"model":model,"messages":[{"role":"system","content":instruction}]+turns+[{"role":"user","content":message}],"max_completion_tokens":2048,"temperature":0.4}
        headers={"Content-Type":"application/json"}
        if provider=="gemini":headers["x-goog-api-key"]=keys[provider]
        else:headers["Authorization"]="Bearer "+keys[provider]
        req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers=headers,method="POST")
        with urllib.request.urlopen(req,timeout=20) as r:result=json.loads(r.read(2_000_000))
        if provider=="openai":
            reply=result.get("output_text") or "\n".join(c.get("text","") for o in result.get("output",[]) for c in o.get("content",[]) if c.get("type")=="output_text")
        elif provider=="gemini":
            candidate=result.get("candidates",[])[0] if result.get("candidates") else {}
            reply="\n".join(part["text"] for part in candidate.get("content",{}).get("parts",[]) if isinstance(part.get("text"),str) and not part.get("thought"))
            if not reply.strip():return local("Gemini returned no usable answer. Local tutor used.")
            if candidate.get("finishReason")=="MAX_TOKENS":reply+="\n\n[Response reached the output limit. Ask a follow-up for more detail.]"
        else:reply=result["choices"][0]["message"].get("content")
        if not isinstance(reply,str) or not reply.strip():raise ValueError("empty response")
        return {"ok":True,"mode":"ai","provider":provider,"model":model,"reply":reply}
    except urllib.error.HTTPError as exc:
        app.logger.warning("Lyra %s returned HTTP %s",provider,exc.code)
        if exc.code in (401,403,429,500,502,503,504):
            with _LYRA_LOCK:_LYRA_COOLDOWN[provider]=_time2.monotonic()+ (60 if exc.code==429 else 20)
        reasons={400:"request or API key rejected",401:"authentication failed",403:"access denied; check project free-tier eligibility and key restrictions",404:"model unavailable; check the exact model ID",429:"quota or rate limit reached; check your AI Studio rate limits if using Gemini",500:"provider error",502:"provider unavailable",503:"provider overloaded",504:"provider timeout"}
        return local(f"{provider.title()} HTTP {exc.code}: {reasons.get(exc.code,'request failed')}. Local tutor used; no other cloud provider was called.")
    except (OSError,ValueError,KeyError,IndexError,TypeError,AttributeError) as exc:
        app.logger.warning("Lyra %s failed: %s",provider,type(exc).__name__)
        return local("Cloud connection or response unavailable; local tutor used.")


def _lyra_keys():
    # No implicit calls to old paid-provider credentials. Opt-in required for legacy providers.
    legacy=os.environ.get("LYRA_ALLOW_OTHER_PROVIDERS", "0")=="1"
    return {"gemini":(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip(),"openai":(os.environ.get("OPENAI_API_KEY") or os.environ.get("LYRA_API_KEY")) if legacy else None,"groq":os.environ.get("GROQ_API_KEY") if legacy else None}


def _lyra_default_provider(keys):
    configured=os.environ.get("LYRA_PROVIDER","gemini").lower().strip()
    if configured=="local":return "local"
    if keys.get(configured):return configured
    return "gemini" if keys.get("gemini") else "local"

LYRA_ULTIMATE_UI = r"""
<style>
#lyra-ultimate-launcher{position:fixed;right:22px;bottom:22px;z-index:180;padding:13px 18px;border-radius:999px;background:linear-gradient(120deg,#6d5dfc,#0891b2);color:white;font-size:11px;font-weight:900;letter-spacing:.12em;box-shadow:0 10px 40px #4f46e566;border:1px solid #ffffff33}
#lyra-ultimate-panel{position:fixed;inset:0;z-index:190;background:#020617dd;backdrop-filter:blur(20px);display:none;align-items:center;justify-content:center;padding:14px}
#lyra-ultimate-panel.open{display:flex}#lyra-ultimate-card{width:min(900px,100%);height:min(780px,95vh);display:grid;grid-template-rows:auto 1fr auto;overflow:hidden;background:linear-gradient(145deg,#0f172a,#020617);border:1px solid #ffffff22;border-radius:25px;box-shadow:0 25px 100px #000b}
#lyra-ultimate-messages{overflow:auto;padding:18px;display:flex;flex-direction:column;gap:10px}.lyra-ultimate-msg{max-width:86%;padding:12px 15px;border-radius:16px;font-size:13px;line-height:1.6;white-space:pre-wrap;overflow-wrap:anywhere}.lyra-ultimate-msg.user{align-self:flex-end;background:#164e63;color:#ecfeff}.lyra-ultimate-msg.bot{align-self:flex-start;background:#1e1b4b;color:#f5f3ff}
#lyra-ultimate-orb{width:76px;height:76px;border-radius:50%;margin:12px auto;background:radial-gradient(circle at 35% 30%,#fff,#a5f3fc 18%,#6366f1 48%,#7c3aed 75%,#090b1a);box-shadow:0 0 48px #6366f177;animation:lyraPulse 2.8s ease-in-out infinite}#lyra-ultimate-orb.active{animation-duration:.6s;box-shadow:0 0 80px #22d3eeaa}@keyframes lyraPulse{50%{transform:scale(1.08);filter:hue-rotate(30deg)}}.lyra-u-btn{padding:10px 13px;border-radius:11px;border:1px solid #ffffff22;background:#ffffff0b;color:#e2e8f0;font-size:10px;font-weight:800}
@media(max-width:600px){ #lyra-ultimate-card{height:96vh}.lyra-ultimate-msg{max-width:96%}}
</style>
<button id="lyra-ultimate-launcher" onclick="lyraUltimateOpen()">✦ LYRA AI</button>
<div id="lyra-ultimate-panel" role="dialog" aria-modal="true" aria-label="Lyra voice assistant"><div id="lyra-ultimate-card">
<header class="p-4 border-b border-white/10 flex justify-between items-center gap-3"><div><div class="text-[10px] uppercase tracking-[.25em] text-cyan-300 font-black">AEROLUNG • PERSONAL ASSISTANT</div><div class="text-xl font-black text-white">Lyra <span class="text-violet-300">Ultimate</span></div><div id="lyra-ultimate-status" class="text-[10px] text-slate-400">Ready • text and voice</div></div><div class="flex gap-2"><button class="lyra-u-btn" onclick="lyraUltimateVoiceToggle()">VOICE: ON</button><button class="lyra-u-btn" onclick="lyraUltimateClose()">CLOSE ✕</button></div></header>
<div class="overflow-hidden flex flex-col"><div class="text-center pt-2"><div id="lyra-ultimate-orb"></div><div class="text-[9px] uppercase tracking-widest text-violet-300 font-black">Wake phrase: “Hey Lyra”</div><div class="text-[10px] text-slate-500">Start listening with the microphone button. Microphone permission required.</div></div><div id="lyra-ultimate-messages" aria-live="polite"><div class="lyra-ultimate-msg bot">Hello! Ask me about respiratory physiology, your simulator values, or say “Hey Lyra” followed by a command.</div></div><div class="px-3 pb-3 flex flex-wrap gap-2 justify-center"><button class="lyra-u-btn" onclick="lyraUltimateQuick('Explain my current values')">EXPLAIN VALUES</button><button class="lyra-u-btn" onclick="lyraUltimateQuick('Open telemetry')">TELEMETRY</button><button class="lyra-u-btn" onclick="lyraUltimateQuick('Show risk')">RISK LENS</button><button class="lyra-u-btn" onclick="lyraUltimateQuick('What can you do?')">HELP</button></div></div>
<footer class="p-4 border-t border-white/10"><div class="lyra-provider-row"><label for="lyra-provider">Response engine</label><select id="lyra-provider" class="glass-input"><option value="local">Local tutor</option><option value="gemini" disabled>Gemini</option><option value="groq" disabled>Groq</option><option value="openai" disabled>OpenAI</option></select><span>Cloud mode sends study prompts to the selected provider.</span></div><div class="flex gap-2"><button id="lyra-ultimate-mic" class="lyra-u-btn" onclick="lyraUltimateListenToggle()">🎙</button><input id="lyra-ultimate-input" class="glass-input rounded-xl px-4 py-3 text-sm flex-1 min-w-0" placeholder="Talk to Lyra or type a question…" onkeydown="if(event.key==='Enter')lyraUltimateSend()"><button class="lyra-u-btn" onclick="lyraUltimateSend()">SEND</button></div><div class="text-[9px] text-slate-500 mt-2 text-center">Educational support only, not diagnosis or real-time patient management. Do not enter identifiable patient information. AI mode sends messages to your configured AI provider.</div></footer>
</div></div>
<script>
(function(){
 const panel=document.getElementById('lyra-ultimate-panel'),feed=document.getElementById('lyra-ultimate-messages'),status=document.getElementById('lyra-ultimate-status'),orb=document.getElementById('lyra-ultimate-orb');let listening=false,rec=null,wakePending=false,voiceOut=true,history=[];
 const lang=()=>({en:'en-US',es:'es-ES',fr:'fr-FR'}[localStorage.getItem('selectedLang')||'en']||'en-US');
 async function checkLyraStatus(){try{const r=await fetch('/api/lyra/status',{headers:{'X-Requested-With':'XMLHttpRequest'}});if(!r.ok)throw new Error('status unavailable');const d=await r.json();const sel=document.getElementById('lyra-provider');for(const o of sel.options)if(o.value!=='local')o.disabled=!d.providers?.[o.value];if(!sel.dataset.chosen&&d.providers?.[d.default_provider])sel.value=d.default_provider;sel.onchange=()=>sel.dataset.chosen='1';state(d.ai_enabled?'Cloud configured · '+sel.selectedOptions[0].textContent:'Local tutor ready · no API key',false)}catch(e){state('Local Core ready • status check unavailable',false)}}
 function bubble(t,who){const d=document.createElement('div');d.className='lyra-ultimate-msg '+who;d.textContent=t;feed.appendChild(d);feed.scrollTop=feed.scrollHeight;}
 function speak(t){if(voiceOut&&window.speechSynthesis){speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(t);u.lang=lang();u.rate=.97;speechSynthesis.speak(u)}}
 function state(t,on){status.textContent=t;orb.classList.toggle('active',!!on)}
 function getContext(){const n=id=>{const e=document.getElementById(id);const raw=e?.value??e?.innerText;const v=parseFloat(String(raw??'').replace(/[^0-9.+-]/g,''));return Number.isFinite(v)?v:null};const vt=n('vt_input'),rr=n('rr');return {preset:document.getElementById('current_preset_id')?.value||document.getElementById('preset_id')?.value||'not selected',metrics:{vt,rr,pip:n('pip'),pplat:n('pplat')??n('val-pplat'),peep:n('peep'),fio2:n('fio2'),pao2:n('val-pao2'),paco2:n('val-paco2'),ph:n('val-ph'),compliance:n('val-compliance'),resistance:n('val-resistance'),shunt:n('val-shunt'),vd_vt:n('val-dead'),minute_vent:(vt!==null&&rr!==null)?Math.round(vt*rr/1000*100)/100:null}}}
 function commandLike(t){return /^(load |open |show |go to |switch to |compare |set |new case|surprise me|give me a case|analyze |voice on|voice off|stop|sleep|cinema|save note)/i.test(t)}
 async function send(t){t=(t||'').trim();if(!t)return;bubble(t,'user');history.push({role:'user',content:t});state('Thinking…',true);
  if(/^(open|show|launch) (the )?(exam|academy|exam academy|examination academy|research|research lab|history|simulation history)$/i.test(t)){window.lyraUltimateClose();const tab=/research/i.test(t)?'research':/history/i.test(t)?'history':'academy';window.aeroNav(tab);const reply='Opened '+tab+'.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return;}
  if(/^(open|show|launch) (the )?(virtual icu|icu|icu lab)$/i.test(t)){window.lyraUltimateClose();window.aeroOpenICU();const reply='Virtual ICU opened.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return;}
  if(/^(open|show|launch) (the )?((lung anatomy|anatomy|3d lung|lung) lab|respiratory disease library|disease library|pathology atlas)$/i.test(t)){window.lyraUltimateClose();window.aeroOpenAnatomy();const reply='Respiratory Disease Library opened.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return;}
  if(/^(open|show|launch) (the )?(mechanics|respiratory mechanics|waveform) lab$/i.test(t)){window.lyraUltimateClose();window.aeroOpenMechanics();const reply='Mechanics Lab opened.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return;}
  if(commandLike(t)&&typeof processLyraCommand==='function'){try{processLyraCommand(t,localStorage.getItem('selectedLang')||'en');const reply=document.getElementById('lyra-status')?.innerText||'Command processed.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return}catch(e){}}
  try{const r=await fetch('/api/lyra/chat',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'XMLHttpRequest'},body:JSON.stringify({message:t,context:getContext(),history:history.slice(-13,-1),provider:document.getElementById('lyra-provider').value})});const d=await r.json();if(!r.ok)throw Error(d.message||'Lyra could not respond.');const reply=d.reply||'No response.';bubble(reply,'bot');history.push({role:'assistant',content:reply});history=history.slice(-16);speak(reply);state(d.mode==='ai'?'AI • '+(d.provider||'cloud')+' • '+(d.model||'ready'):(d.notice||'Local mode • AI optional'),false)}catch(e){bubble(e.message||'Connection error.','bot');state('Connection issue',false)}}
 window.lyraUltimateOpen=()=>{panel.classList.add('open');checkLyraStatus();document.getElementById('lyra-ultimate-input')?.focus()};window.lyraUltimateClose=()=>{panel.classList.remove('open');if(listening)stop()};window.lyraUltimateQuick=t=>send(t);window.lyraUltimateSend=()=>{const e=document.getElementById('lyra-ultimate-input');const t=e.value;e.value='';send(t)};
 window.lyraUltimateVoiceToggle=()=>{voiceOut=!voiceOut;const b=document.querySelector('#lyra-ultimate-card header button');if(b)b.textContent='VOICE: '+(voiceOut?'ON':'OFF');if(!voiceOut&&speechSynthesis)speechSynthesis.cancel()};
 function stop(){listening=false;wakePending=false;try{rec?.stop()}catch(e){}rec=null;document.getElementById('lyra-ultimate-mic').textContent='🎙';state('Voice standby',false)}
 function start(){const SR=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SR){state('Speech recognition unavailable. Use Chrome or Edge.',false);return}if(!window.isSecureContext&&location.hostname!=='localhost'&&location.hostname!=='127.0.0.1'){state('Voice input requires HTTPS or localhost.',false);return}rec=new SR();rec.continuous=true;rec.interimResults=false;rec.lang=lang();rec.onstart=()=>{listening=true;document.getElementById('lyra-ultimate-mic').textContent='■';state('Listening for “Hey Lyra”…',true)};rec.onresult=e=>{for(let i=e.resultIndex;i<e.results.length;i++){if(!e.results[i].isFinal)continue;const heard=e.results[i][0].transcript.trim();const m=heard.match(/(?:hey |hi |okay |ok )?lyra[\s,:-]*(.*)$/i);if(wakePending){wakePending=false;send(heard)}else if(m){const cmd=(m[1]||'').trim();if(cmd)send(cmd);else{wakePending=true;state('I’m listening. What would you like?',true);speak('I’m listening.')}}}};rec.onerror=e=>{if(e.error==='not-allowed'||e.error==='service-not-allowed'){state('Microphone permission denied. Allow access in browser settings.',false);stop()}else if(e.error!=='no-speech')state('Voice issue: '+e.error,false)};rec.onend=()=>{if(listening){try{rec.start()}catch(e){stop()}}};try{rec.start()}catch(e){state('Could not start microphone. Try again.',false)}}
 window.lyraUltimateListenToggle=()=>listening?stop():start();window.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.shiftKey&&e.key.toLowerCase()==='y'){e.preventDefault();window.lyraUltimateOpen()}if(e.key==='Escape'&&panel.classList.contains('open'))window.lyraUltimateClose()});window.addEventListener('beforeunload',()=>{try{rec?.stop()}catch(e){}});
})();
</script>
"""

# Attach the optional assistant after its HTML/JavaScript has been defined.
DASHBOARD_HTML = DASHBOARD_HTML.replace('</body>', LYRA_ULTIMATE_UI + '\n</body>')

# Independent mechanics lab: static markup protected from Jinja parsing.
MECHANICS_LAB_UI = r"""{% raw %}
<style>
#al-mechanics{width:min(1440px,96vw);max-height:94vh;max-height:94dvh;margin:auto;padding:0;overflow:auto;color:#e2e8f0;background:#091321;border:1px solid #345069;border-radius:22px;box-shadow:0 25px 100px #000a;font:14px/1.5 system-ui,sans-serif;color-scheme:dark}
#al-mechanics::backdrop{background:#020617dd;backdrop-filter:blur(8px)}
#al-mechanics *{box-sizing:border-box}#al-mechanics button,#al-mechanics select{font:inherit;color:#e2e8f0;background:#162539;border:1px solid #39536d;border-radius:9px;padding:8px 12px;cursor:pointer}#al-mechanics button:hover{border-color:#67e8f9}#al-mechanics button:focus-visible,#al-mechanics input:focus-visible,#al-mechanics select:focus-visible{outline:2px solid #67e8f9;outline-offset:3px}#al-mechanics h2,#al-mechanics h3{margin:0;font-weight:700}#al-mechanics h2{font-size:24px;color:#f8fafc}#al-mechanics h3{font-size:14px;color:#e2e8f0}#al-mechanics p{margin:0}#al-mechanics small{color:#a3b8cc}#al-mechanics .al-head{display:flex;justify-content:space-between;align-items:center;padding:20px 24px;border-bottom:1px solid #253b52;gap:12px}#al-mechanics .al-eyebrow{color:#67e8f9;font-size:10px;letter-spacing:.18em;font-weight:800}#al-mechanics .al-toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:14px 24px}#al-mechanics .al-grid{display:grid;grid-template-columns:285px minmax(0,1fr);gap:14px;padding:0 24px 24px}#al-mechanics .al-card{background:#101e2e;border:1px solid #253b52;border-radius:14px;padding:15px;min-width:0}#al-mechanics .al-controls{display:grid;gap:14px;align-content:start}#al-mechanics .al-control{display:grid;gap:5px}#al-mechanics .al-control label{display:flex;justify-content:space-between;gap:8px;font-size:12px;color:#b9ccdf}#al-mechanics output{color:#67e8f9;font-weight:700;font-variant-numeric:tabular-nums}#al-mechanics input[type=range]{width:100%;accent-color:#22d3ee;cursor:pointer}#al-mechanics .al-results{display:grid;gap:12px;align-content:start;min-width:0}#al-mechanics .al-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}#al-mechanics .al-kpi{background:#101e2e;border:1px solid #253b52;border-radius:12px;padding:10px}#al-mechanics .al-kpi b{display:block;color:#e0f2fe;font-size:20px;font-variant-numeric:tabular-nums}#al-mechanics .al-kpi small{font-size:11px}#al-mechanics .al-plots{display:grid;grid-template-columns:1fr 1fr;gap:10px}#al-mechanics .al-wide{grid-column:1/-1}#al-mechanics svg.al-plot{width:100%;display:block;overflow:visible}#al-mechanics .al-legend{font-size:11px;color:#a3b8cc;display:flex;gap:15px;flex-wrap:wrap}#al-mechanics .al-note{padding:12px;border-left:3px solid #22d3ee;background:#0c2533;border-radius:6px;font-size:13px;white-space:pre-line}#al-mechanics .al-warn{color:#fcd34d}#al-mechanics .al-actions{display:flex;gap:8px;flex-wrap:wrap}#al-mechanics .al-hidden{display:none!important}#al-mechanics .al-primary{background:#0e7490;border-color:#22d3ee;color:white;font-weight:700}#al-mechanics .al-small{font-size:11px}#al-mechanics .al-controls select{width:100%}
@media(max-width:850px){ #al-mechanics .al-grid{grid-template-columns:1fr;padding:0 12px 12px}#al-mechanics .al-controls{grid-template-columns:repeat(2,minmax(0,1fr))}#al-mechanics .al-head,#al-mechanics .al-toolbar{padding:12px}#al-mechanics .al-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:480px){ #al-mechanics .al-controls,#al-mechanics .al-plots{grid-template-columns:1fr}#al-mechanics h2{font-size:19px}}
</style>
<dialog id="al-mechanics" aria-labelledby="al-title">
 <header class="al-head"><div><div class="al-eyebrow">AEROLUNG / NEXUS LAB 01</div><h2 id="al-title">Respiratory Mechanics Laboratory</h2><small>Passive single-compartment model · Educational simulation only</small></div><button type="button" id="al-close" aria-label="Close mechanics lab">Close ×</button></header>
 <div class="al-toolbar"><button type="button" class="al-primary" id="al-import">Import dashboard inputs</button><button type="button" id="al-baseline">Capture comparison</button><button type="button" id="al-clear">Clear comparison</button><button type="button" id="al-play">Pause cursor</button><button type="button" id="al-export">Export CSV</button><small id="al-source" role="status">Independent lab · no dashboard values changed</small></div>
 <div class="al-grid">
 <section class="al-card al-controls" aria-label="Model controls">
  <div class="al-wide"><h3>Experiment controls</h3><small>Move a slider to recompute every graph.</small></div>
  <div class="al-control al-wide"><label for="al-preset">Mechanics scenario</label><select id="al-preset"><option value="normal">Normal model</option><option value="obstructive">High resistance / obstruction</option><option value="restrictive">Low compliance / restriction</option><option value="trap">Short expiration / air trapping</option><option value="custom">Custom / imported</option></select></div>
  <div class="al-control al-wide"><label for="al-mode">Ventilation model</label><select id="al-mode"><option value="vc">Volume control · constant flow</option><option value="pc">Pressure control · constant pressure</option></select></div>
  <div class="al-control" id="al-vt-group"><label for="al-vt">Delivered VT <output id="al-vt-val"></output></label><input id="al-vt" type="range" min="150" max="900" step="10" value="500"></div>
  <div class="al-control al-hidden" id="al-pc-group"><label for="al-pc">Inspiratory pressure above PEEP <output id="al-pc-val"></output></label><input id="al-pc" type="range" min="2" max="35" step="0.5" value="15"></div>
  <div class="al-control"><label for="al-rr">Rate <output id="al-rr-val"></output></label><input id="al-rr" type="range" min="5" max="40" step="1" value="14"></div>
  <div class="al-control"><label for="al-c">Compliance <output id="al-c-val"></output></label><input id="al-c" type="range" min="10" max="120" step="1" value="55"></div>
  <div class="al-control"><label for="al-r">Resistance <output id="al-r-val"></output></label><input id="al-r" type="range" min="2" max="60" step="1" value="6"></div>
  <div class="al-control"><label for="al-peep">External PEEP <output id="al-peep-val"></output></label><input id="al-peep" type="range" min="0" max="20" step="1" value="5"></div>
  <div class="al-control"><label for="al-ie">I:E ratio <output id="al-ie-val"></output></label><input id="al-ie" type="range" min="0.5" max="6" step="0.1" value="2"></div>
  <div class="al-control" id="al-hold-group"><label for="al-hold">Inspiratory hold (% of Ti) <output id="al-hold-val"></output></label><input id="al-hold" type="range" min="0" max="35" step="5" value="15"></div>
  <div class="al-note al-wide al-small">This sandbox uses equal inspiratory and expiratory resistance, linear compliance and no spontaneous effort, leak or recruitment. Scenarios are illustrative, not diagnostic or treatment settings.</div>
 </section>
 <div class="al-results">
  <div class="al-kpis" id="al-kpis" aria-label="Calculated model metrics"></div>
  <div class="al-card" id="al-comparison-card"><h3>Captured baseline comparison</h3><p id="al-comparison-status" role="status" class="al-note">No baseline captured. Select Capture comparison, then change a setting.</p><div id="al-comparison-table" style="overflow-x:auto"></div></div>
  <div class="al-card"><h3>Mechanics interpretation</h3><p class="al-note" id="al-interpret" aria-live="polite"></p><div class="al-actions" style="margin-top:10px"><button type="button" id="al-lyra">Ask Lyra about time constants</button></div></div>
  <div class="al-legend"><span style="color:#67e8f9">━━ Current model</span><span style="color:#a3b8cc">┄┄ Captured comparison</span><span>│ Animated time cursor</span><span id="al-phase"></span></div>
  <div class="al-plots">
    <div class="al-card al-wide"><h3>Airway pressure–time</h3><svg class="al-plot" id="al-pressure" role="img" aria-label="Airway pressure versus time" viewBox="0 0 760 175"></svg></div>
    <div class="al-card al-wide"><h3>Flow–time</h3><svg class="al-plot" id="al-flow" role="img" aria-label="Flow versus time" viewBox="0 0 760 175"></svg></div>
    <div class="al-card al-wide"><h3>Volume–time</h3><small>Volume above equilibrium at external PEEP (not absolute lung volume)</small><svg class="al-plot" id="al-volume" role="img" aria-label="Relative lung volume versus time" viewBox="0 0 760 175"></svg></div>
    <div class="al-card"><h3>Pressure–volume loop</h3><svg class="al-plot" id="al-pv" role="img" aria-label="Pressure volume loop" viewBox="0 0 380 240"></svg></div>
    <div class="al-card"><h3>Flow–volume loop</h3><svg class="al-plot" id="al-fv" role="img" aria-label="Flow volume loop" viewBox="0 0 380 240"></svg></div>
  </div>
  <small>All graphs are mathematically generated. Negative flow represents expiration. Model pressure and volume are not clinical measurements. Comparison captures the entire independent lab model, including its cycle duration.</small>
 </div></div>
</dialog>
<script>
(function(){
'use strict';
// MODEL_START
function computeMechanics(p){
 const C=p.c/1000,R=p.r,tau=C*R,T=60/p.rr,Ti=T/(1+p.ie),Te=T-Ti;
 const vc=p.mode==='vc',hold=vc?Ti*p.hold/100:0,tf=Ti-hold;
 const ae=Math.exp(-Te/tau),ai=Math.exp(-Ti/tau);
 // Periodic steady state above equilibrium volume at externally applied PEEP.
 const v0=vc?(p.vt/1000)*ae/(-Math.expm1(-Te/tau)):(C*p.pc)*(-Math.expm1(-Ti/tau))*ae/(-Math.expm1(-T/tau));
 const vi=vc?v0+p.vt/1000:C*p.pc+(v0-C*p.pc)*ai;
 const F=vc?(p.vt/1000)/tf:0;
 const pip=vc?p.peep+vi/C+R*F:p.peep+p.pc;
 const palvEnd=p.peep+vi/C,auto=v0/C,vt=(vi-v0)*1000;
 const sample=(t,phase)=>{
  let v,f,aw;
  if(phase==='inspire'){
   if(vc){v=v0+F*t;f=F;aw=p.peep+v/C+R*f;}
   else{v=C*p.pc+(v0-C*p.pc)*Math.exp(-t/tau);f=(p.pc-v/C)/R;aw=p.peep+p.pc;}
  }else if(phase==='hold'){v=vi;f=0;aw=palvEnd;}
  else{v=vi*Math.exp(-(t-Ti)/tau);f=-v/tau;aw=p.peep;}
  return {t,p:aw,f:f*60,v:v*1000,alv:p.peep+v/C,phase};
 };
 const points=[];
 function add(a,b,phase){if(b<=a)return;for(let i=0;i<=100;i++)points.push(sample(a+(b-a)*i/100,phase));}
 add(0,tf,'inspire');add(tf,Ti,'hold');add(Ti,T,'expire');points.push(sample(0,'inspire'));points[points.length-1].t=T;
 return {points,T,Ti,Te,tf,tau,pip,palvEnd,auto,vt,mv:vt*p.rr/1000,endFlow:-(v0/tau)*60,teTau:Te/tau,p,plateauMeasured:vc&&hold>0};
}
// MODEL_END
const $=id=>document.getElementById('al-'+id),dlg=$('mechanics');
const keys=['vt','pc','rr','c','r','peep','ie','hold'];
const units={vt:' mL',pc:' cmH₂O',rr:' /min',c:' mL/cmH₂O',r:' cmH₂O/L/s',peep:' cmH₂O',ie:'',hold:'%'};
const presets={normal:[500,15,14,55,6,5,2,15],obstructive:[500,15,16,65,28,5,3,15],restrictive:[400,20,22,20,7,8,2,15],trap:[500,15,30,65,35,5,1,15]};
const colors={p:'#67e8f9',f:'#5eead4',v:'#c4b5fd'};
let current,baseline=null,charts=[],playing=!window.matchMedia('(prefers-reduced-motion: reduce)').matches,frame=0,start=0;
function params(){return Object.fromEntries([['mode',$('mode').value],...keys.map(k=>[k,Number($(k).value)])]);}
function set(k,value){const e=$(k);e.value=Math.max(Number(e.min),Math.min(Number(e.max),value));}
function loadPreset(){const a=presets[$('preset').value];if(!a)return;keys.forEach((k,i)=>set(k,a[i]));$('source').textContent='Illustrative scenario · independent lab';refresh();}
function readMain(id){const el=document.getElementById(id);const raw=el?.value??el?.textContent;if(raw==null||String(raw).trim()==='')return NaN;return Number(raw);}
function importMain(){let clipped=[],missing=[];const mapping={vt:'vt_input',rr:'rr',peep:'peep',ie:'ie_ratio',c:'val-compliance',r:'val-resistance'};for(const [k,id] of Object.entries(mapping)){const n=readMain(id);if(!Number.isFinite(n)||((k==='c'||k==='r')&&n<=0)){missing.push(k);continue;}set(k,n);if(Math.abs(Number($(k).value)-n)>0.0001)clipped.push(k);}const dp=readMain('pip')-readMain('peep');if(Number.isFinite(dp))set('pc',dp);$('preset').value='custom';$('source').textContent='Imported dashboard values; C/R from last calculated results.'+(clipped.length?' Rounded/clamped: '+clipped.join(', ')+'.':'')+(missing.length?' Unavailable (kept prior): '+missing.join(', ')+'.':'');refresh();}
function el(tag,attrs,text){const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs||{}))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e;}
function plot(id,xkey,ykey,xlabel,ylabel){const svg=$(id),isTime=xkey==='t',w=isTime?760:380,h=isTime?175:240,l=55,r=w-16,top=13,b=h-35;svg.replaceChildren();const datasets=[current.points,...(baseline?[baseline.points]:[])],all=datasets.flat();let xmin=Math.min(0,...all.map(d=>d[xkey])),xmax=Math.max(...all.map(d=>d[xkey])),ymin=Math.min(0,...all.map(d=>d[ykey])),ymax=Math.max(0,...all.map(d=>d[ykey]));if(xmax<=xmin)xmax=xmin+1;if(ymax<=ymin)ymax=ymin+1;const pad=(ymax-ymin)*.1;ymin-=pad;ymax+=pad;const X=x=>l+(x-xmin)/(xmax-xmin)*(r-l),Y=y=>b-(y-ymin)/(ymax-ymin)*(b-top);
 for(let i=0;i<=4;i++){const xx=xmin+(xmax-xmin)*i/4,yy=ymin+(ymax-ymin)*i/4;svg.append(el('line',{x1:X(xx),x2:X(xx),y1:top,y2:b,stroke:'#233a50'}),el('line',{x1:l,x2:r,y1:Y(yy),y2:Y(yy),stroke:'#233a50'}),el('text',{x:X(xx),y:b+13,'text-anchor':'middle',fill:'#a3b8cc','font-size':9},xx.toFixed(isTime?1:0)),el('text',{x:l-5,y:Y(yy)+3,'text-anchor':'end',fill:'#a3b8cc','font-size':9},yy.toFixed(ykey==='p'?1:0)));}
 svg.append(el('line',{x1:l,x2:r,y1:Y(0),y2:Y(0),stroke:'#658299','stroke-dasharray':'3 4'}),el('text',{x:(l+r)/2,y:h-5,'text-anchor':'middle',fill:'#a3b8cc','font-size':10},xlabel),el('text',{x:12,y:(top+b)/2,transform:`rotate(-90 12 ${(top+b)/2})`,'text-anchor':'middle',fill:'#a3b8cc','font-size':10},ylabel));
 if(isTime){svg.append(el('line',{x1:X(current.Ti),x2:X(current.Ti),y1:top,y2:b,stroke:'#2b7790','stroke-dasharray':'3 4'}));}
 datasets.slice().reverse().forEach((data,i)=>{const isBase=baseline&&i===0;svg.append(el('polyline',{points:data.map(d=>`${X(d[xkey]).toFixed(2)},${Y(d[ykey]).toFixed(2)}`).join(' '),fill:'none',stroke:isBase?'#94a3b8':colors[ykey],'stroke-width':isBase?1.4:2.2,'stroke-dasharray':isBase?'5 4':'none','stroke-linejoin':'round'}));});
 const cursor=el('line',{x1:l,x2:l,y1:top,y2:b,stroke:'#f8fafc','stroke-width':1,opacity:.6});if(isTime)svg.append(cursor);const dot=el('circle',{cx:l,cy:b,r:4,fill:'#fff',stroke:'#0e7490','stroke-width':1.5});svg.append(dot);charts.push({X,Y,xkey,ykey,cursor,dot,isTime});}
function comparisonTable(){const holder=$('comparison-table'),status=$('comparison-status');holder.replaceChildren();if(!baseline){status.textContent='No baseline captured. Select Capture comparison, then change a setting.';$('baseline').textContent='Capture comparison';return;}const same=JSON.stringify(current.p)===JSON.stringify(baseline.p);status.textContent=same?'Baseline captured successfully. Current settings match the baseline; change any input to see differences.':'Baseline captured · showing current minus baseline. Dashed traces show the baseline.';$('baseline').textContent='Replace baseline';const table=document.createElement('table');table.style.cssText='width:100%;border-collapse:collapse;font-size:12px;text-align:right';const rows=[['Metric','Baseline','Current','Change'],...([['Tidal volume (mL)','vt'],['Peak pressure (cmH₂O)','pip'],['End-inspiratory alveolar P (cmH₂O)','palvEnd'],['Intrinsic PEEP (cmH₂O)','auto'],['Time constant (s)','tau'],['Minute ventilation (L/min)','mv']].map(([label,k])=>{const b=baseline[k],c=current[k],d=c-b;return [label,b.toFixed(2),c.toFixed(2),(d>0?'+':'')+d.toFixed(2)];}))];rows.forEach((row,i)=>{const tr=document.createElement('tr');row.forEach((value,j)=>{const td=document.createElement(i===0?'th':'td');td.textContent=value;td.style.cssText='padding:7px 5px;border-bottom:1px solid #29425a;'+(j===0?'text-align:left':'');tr.append(td);});table.append(tr);});holder.append(table);}
function refresh(){const p=params();keys.forEach(k=>{$(k+'-val').textContent=k==='ie'?'1 : '+p[k].toFixed(1):p[k]+units[k];});$('vt-group').classList.toggle('al-hidden',p.mode==='pc');$('pc-group').classList.toggle('al-hidden',p.mode==='vc');$('hold-group').classList.toggle('al-hidden',p.mode==='pc');current=computeMechanics(p);comparisonTable();const m=current;
 const cards=[['Tidal volume',m.vt.toFixed(0),'mL'],['Peak airway pressure',m.pip.toFixed(1),'cmH₂O'],[m.plateauMeasured?'Plateau pressure':'End-inspiratory alveolar P',m.palvEnd.toFixed(1),'cmH₂O'],['Intrinsic PEEP (model)',m.auto.toFixed(2),'cmH₂O'],['Time constant',m.tau.toFixed(2),'s'],['Expiratory time',m.Te.toFixed(2),'s'],['Minute ventilation',m.mv.toFixed(2),'L/min'],['Expiration / τ',m.teTau.toFixed(1),'time constants']];$('kpis').replaceChildren(...cards.map(([label,val,unit])=>{const d=document.createElement('div');d.className='al-kpi';const s=document.createElement('small');s.textContent=label;const b=document.createElement('b');b.textContent=val;const u=document.createElement('small');u.textContent=unit;d.append(s,b,u);return d;}));
 let notes=[`τ = R × C = ${m.tau.toFixed(2)} s. Expiration lasts ${m.teTau.toFixed(1)} time constants.`];if(m.teTau<3)notes.push('Incomplete passive emptying is prominent in this model; the expiratory flow may still be negative at the next breath.');else notes.push('The model has more time for passive emptying.');if(p.mode==='vc'){notes.push(`Constant-flow inspiration: modeled peak-to-end-inspiratory alveolar pressure difference ${(m.pip-m.palvEnd).toFixed(1)} cmH₂O is the resistive pressure component.`);if(!m.plateauMeasured)notes.push('No hold is set: the model estimates end-inspiratory alveolar pressure, not a measured plateau.');}else notes.push('Pressure control: inspiratory flow decays as alveolar pressure approaches set airway pressure; delivered VT depends on resistance, compliance and inspiratory time.');notes.push('Compare with a captured baseline to isolate effects of changing one variable.');$('interpret').textContent=notes.join('\n');$('interpret').classList.toggle('al-warn',m.teTau<3);charts=[];plot('pressure','t','p','Time (s)','cmH₂O');plot('flow','t','f','Time (s)','L/min');plot('volume','t','v','Time (s)','mL');plot('pv','p','v','Airway P (cmH₂O)','mL');plot('fv','v','f','Volume (mL)','L/min');start=performance.now();drawCursor(0);}
function drawCursor(t){if(!current)return;const d=current.points.find(q=>q.t>=t)||current.points[0];for(const g of charts){g.dot.setAttribute('cx',g.X(d[g.xkey]));g.dot.setAttribute('cy',g.Y(d[g.ykey]));if(g.isTime){g.cursor.setAttribute('x1',g.X(d.t));g.cursor.setAttribute('x2',g.X(d.t));}}$('phase').textContent=d.phase==='inspire'?'INSPIRATION':d.phase==='hold'?'INSPIRATORY HOLD':'EXPIRATION';}
function tick(now){if(!dlg.open||!playing){frame=0;return;}drawCursor(((now-start)/1000)%current.T);frame=requestAnimationFrame(tick);}
function play(){cancelAnimationFrame(frame);frame=0;$('play').textContent=playing?'Pause cursor':'Play cursor';if(playing&&dlg.open){start=performance.now();frame=requestAnimationFrame(tick);}}
window.aeroComputeMechanics=computeMechanics;window.aeroMechanicsParams=()=>params();
window.aeroOpenMechanics=()=>{if(!dlg.open){dlg.showModal();refresh();play();}};
$('close').addEventListener('click',()=>dlg.close());dlg.addEventListener('close',()=>{cancelAnimationFrame(frame);frame=0;});$('preset').addEventListener('change',loadPreset);$('mode').addEventListener('change',refresh);keys.forEach(k=>$(k).addEventListener('input',()=>{$('preset').value='custom';$('source').textContent='Custom lab settings · independent of dashboard';refresh();}));$('import').addEventListener('click',importMain);$('baseline').addEventListener('click',()=>{baseline=current;refresh();$('source').textContent='Comparison captured · adjust settings to compare';});$('clear').addEventListener('click',()=>{baseline=null;refresh();$('source').textContent='Comparison cleared';});$('play').addEventListener('click',()=>{playing=!playing;play();});$('lyra').addEventListener('click',()=>{dlg.close();if(typeof window.lyraUltimateOpen==='function'){window.lyraUltimateOpen();window.lyraUltimateQuick('Explain respiratory time constants');}});
$('export').addEventListener('click',()=>{const lines=['series,mode,compliance_mL_per_cmH2O,resistance_cmH2O_per_L_s,PEEP_cmH2O,RR_per_min,IE_expiratory_ratio,time_s,phase,airway_pressure_cmH2O,alveolar_pressure_cmH2O,flow_L_min,relative_volume_mL'];for(const [name,data] of [['current',current],['comparison',baseline]]){if(!data)continue;for(const d of data.points){lines.push([name,data.p.mode,data.p.c,data.p.r,data.p.peep,data.p.rr,data.p.ie,d.t.toFixed(5),d.phase,d.p.toFixed(5),d.alv.toFixed(5),d.f.toFixed(5),d.v.toFixed(5)].join(','));}}const url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/csv'}));const a=document.createElement('a');a.href=url;a.download='aerolung-mechanics.csv';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);});
})();
</script>
{% endraw %}"""
DASHBOARD_HTML = DASHBOARD_HTML.replace('</body>', MECHANICS_LAB_UI + '\n</body>')
DASHBOARD_HTML = DASHBOARD_HTML.replace('    <!-- MAIN CONTENT AREA -->', '    <div class="px-6 pt-3"><button type="button" onclick="aeroOpenMechanics()" class="px-3 py-2 rounded-xl text-xs font-bold text-cyan-200 bg-cyan-900/30 border border-cyan-400/30">∿ Mechanics Lab</button> <span class="text-xs text-slate-400 ml-2">Interactive pressure, flow & volume loops</span></div>\n    <!-- MAIN CONTENT AREA -->', 1)

# ==========================================
# NEXUS LAB 02 — Respiratory disease library — no anatomical renderers
# ==========================================
ANATOMY_LAB_UI = r"""{% raw %}
<style>
#an-lab{width:min(1140px,96vw);max-height:94vh;overflow:auto;margin:auto;padding:0;border:1px solid #345069;border-radius:18px;background:#081321;color:#e2e8f0;color-scheme:dark;font:14px/1.6 system-ui,sans-serif}#an-lab::backdrop{background:#020617de;backdrop-filter:blur(6px)}#an-lab *{box-sizing:border-box}#an-lab [hidden]{display:none!important}#an-lab h2,#an-lab h3{margin:0;color:#f1f5f9}#an-lab small{color:#a8bdd0}#an-lab button,#an-lab select,#an-lab input[type=search]{background:#15263a;border:1px solid #3a566e;color:#e2e8f0;border-radius:8px;padding:9px 12px;font:inherit;max-width:100%}#an-lab button{cursor:pointer}#an-lab button:hover{border-color:#67e8f9}#an-lab :focus-visible{outline:2px solid #67e8f9;outline-offset:2px}.an-head,.an-tools{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;padding:16px 20px;border-bottom:1px solid #263d54}.an-tools{justify-content:flex-start}.an-grid{display:grid;grid-template-columns:minmax(235px,300px) minmax(0,1fr);gap:14px;padding:16px 20px}.an-card{background:#101e2e;border:1px solid #263d54;border-radius:12px;padding:16px;min-width:0}.an-control{margin:12px 0}.an-control label{display:flex;justify-content:space-between;gap:8px;font-size:12px}.an-control input,.an-control select{width:100%;accent-color:#67e8f9}.an-control output{color:#83dfed;font-weight:700}.an-kicker{font-size:11px;color:#80deea;letter-spacing:.14em;font-weight:700}.an-kpis{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;margin:14px 0}.an-kpi{background:#0b1725;border:1px solid #294056;padding:12px;border-radius:9px}.an-kpi b{display:block;font-size:25px;color:#9ee8ed;font-variant-numeric:tabular-nums}.an-sections{display:grid;gap:10px;margin-top:14px}.an-section{padding:12px 0;border-top:1px solid #2b4156}.an-section p{margin:6px 0}.an-search{width:100%;margin:10px 0}.an-table{width:100%;border-collapse:collapse}.an-table td,.an-table th{padding:9px 5px;border-bottom:1px solid #263d54;text-align:left}.an-table th{color:#abc4d6;font-size:12px}.an-table td:last-child{font-variant-numeric:tabular-nums;color:#9ee8ed}.an-main{min-width:0}.an-note{color:#a8bdd0;font-size:12px}@media(max-width:760px){.an-grid{grid-template-columns:1fr;padding:10px}.an-head,.an-tools{padding:12px}}
</style>
<dialog id="an-lab" aria-labelledby="an-title">
<header class="an-head"><div><div class="an-kicker">AEROLUNG / NEXUS LAB 02</div><h2 id="an-title">Respiratory Disease Library</h2><small>Pathophysiology · Gas exchange · Numerical mechanics</small></div><button type="button" id="an-close">Close ×</button></header>
<div class="an-tools"><button type="button" id="an-import">Import Mechanics Lab</button><button type="button" id="an-mechanics">Open Mechanics Lab</button><button type="button" id="an-ask">Ask Lyra about this condition</button><small id="an-status" role="status">Independent educational model</small></div>
<div class="an-grid"><aside class="an-card"><h3>Condition explorer</h3><label for="an-search" class="an-note">Search by disease or affected system</label><input class="an-search" type="search" id="an-search" placeholder="e.g. asthma, pleura, edema"><small id="an-count" role="status"></small>
<div class="an-control"><label for="an-preset">Respiratory condition</label><select id="an-preset"><option value="normal">Normal respiratory system</option><option value="asthma">Asthma / bronchospasm</option><option value="emphysema">COPD / emphysema</option><option value="ards">Severe ARDS</option><option value="mild_ards">Mild ARDS</option><option value="ards_mod">Moderate ARDS</option><option value="fibrosis">Pulmonary fibrosis</option><option value="pe">Pulmonary embolism</option><option value="pneumonia">Lobar pneumonia</option><option value="neuro">Neuromuscular pump failure</option><option value="obesity">Obesity hypoventilation syndrome</option><option value="pneumothorax">Tension pneumothorax</option><option value="edema">Cardiogenic pulmonary edema</option><option value="cf">Cystic fibrosis</option><option value="kypho">Kyphoscoliosis</option><option value="bronch">Bronchiectasis</option><option value="atelectasis">Lobar atelectasis</option><option value="flail">Flail chest</option><option value="p_htn">Pulmonary hypertension</option><option value="co_poison">Carbon monoxide toxicity</option><option value="chronic_bronchitis">Chronic bronchitis</option><option value="effusion">Pleural effusion</option><option value="aspiration">Aspiration pneumonitis</option><option value="tb">Pulmonary tuberculosis</option><option value="cancer">Lung cancer</option><option value="contusion">Pulmonary contusion</option><option value="custom">Custom / imported mechanics</option></select></div>
<div class="an-control"><label for="an-mode">Ventilation mode</label><select id="an-mode"><option value="pc">Pressure control</option><option value="vc">Volume control</option></select></div>
<div class="an-control" id="an-pc-row"><label for="an-pc">Pressure above PEEP <output id="an-pc-v"></output></label><input id="an-pc" type="range" min="2" max="35" step="0.5" value="10"></div>
<div class="an-control" id="an-vt-row" hidden><label for="an-vt">Tidal volume <output id="an-vt-v"></output></label><input id="an-vt" type="range" min="150" max="900" step="10" value="500"></div>
<div class="an-control"><label for="an-c">Compliance <output id="an-c-v"></output></label><input id="an-c" type="range" min="10" max="120" step="1" value="55"></div>
<div class="an-control"><label for="an-r">Resistance <output id="an-r-v"></output></label><input id="an-r" type="range" min="2" max="60" step="1" value="6"></div>
<div class="an-control"><label for="an-rr">Breathing rate <output id="an-rr-v"></output></label><input id="an-rr" type="range" min="5" max="40" step="1" value="14"></div>
<div class="an-control"><label for="an-ie">I:E (1 : x) <output id="an-ie-v"></output></label><input id="an-ie" type="range" min="0.5" max="6" step="0.1" value="2"></div>
<div class="an-control"><label for="an-peep">External PEEP <output id="an-peep-v"></output></label><input id="an-peep" type="range" min="0" max="20" step="1" value="5"></div>
<div class="an-control" id="an-hold-row" hidden><label for="an-hold">Inspiratory hold <output id="an-hold-v"></output></label><input id="an-hold" type="range" min="0" max="35" step="5" value="15"></div>
<small>Illustrative teaching inputs, not clinical thresholds or treatment settings. Changes here do not overwrite the main simulator.</small></aside>
<main class="an-main"><section class="an-card"><div class="an-kicker">SELECTED CONDITION</div><h2 id="an-name"></h2><small id="an-location"></small><div class="an-sections"><div class="an-section"><h3>Pathophysiology</h3><p id="an-finding"></p></div><div class="an-section"><h3>Gas exchange</h3><p id="an-micro-note"></p></div></div></section>
<section class="an-card" style="margin-top:12px"><div class="an-kicker">RESPIRATORY MECHANICS</div><h3>Model output</h3><div class="an-kpis"><div class="an-kpi"><small>Delivered tidal volume</small><b id="an-k-vt">—</b><small>mL / breath</small></div><div class="an-kpi"><small>Peak airway pressure</small><b id="an-k-pip">—</b><small>cmH₂O</small></div><div class="an-kpi"><small>Intrinsic PEEP</small><b id="an-k-auto">—</b><small>cmH₂O · model</small></div><div class="an-kpi"><small>Time constant</small><b id="an-k-tau">—</b><small>seconds</small></div></div><p id="an-interpret"></p><table class="an-table"><thead><tr><th>Parameter</th><th>Current model</th></tr></thead><tbody id="an-values"></tbody></table><p class="an-note">The passive single-compartment model cannot directly simulate gas exchange, regional pathology, anatomical deformation, recruitment or clinical treatment response. See Mechanics Lab for waveforms and comparisons.</p></section></main></div></dialog>
<script>
(function(){'use strict';
const $=id=>document.getElementById('an-'+id),dlg=$('lab');
const keys=['vt','pc','c','r','rr','ie','peep','hold'],units={vt:' mL',pc:' cmH₂O',c:' mL/cmH₂O',r:' cmH₂O/L/s',rr:' /min',ie:'',peep:' cmH₂O',hold:'%'};
const cases={"normal":{"label":"Normal respiratory system","region":"Normal","desc":"Patent airways, thin septa and perfused alveoli.","micro":"Balanced ventilation and perfusion.","p":[500,10,55,6,14,2,5,15]},"asthma":{"label":"Asthma / bronchospasm","region":"Airways","desc":"Smooth muscle contraction, mucosal edema and mucus narrow the conducting airways.","micro":"Variable low V/Q; alveoli are not usually destroyed.","p":[500,10,60,35,16,3,5,15]},"emphysema":{"label":"COPD / emphysema","region":"Alveolar walls","desc":"Loss of alveolar septa and elastic recoil; enlarged airspaces.","micro":"Reduced exchange area and heterogeneous V/Q.","p":[500,10,95,25,14,3,5,15]},"ards":{"label":"Severe ARDS","region":"Alveolar barrier","desc":"Diffuse permeability injury, protein-rich edema and collapse.","micro":"Intrapulmonary shunt can be prominent.","p":[400,16,20,9,28,1.5,10,15]},"mild_ards":{"label":"Mild ARDS","region":"Alveolar barrier","desc":"Patchy permeability edema and reduced aeration.","micro":"Low V/Q and shunt.","p":[400,16,38,8,20,2,8,15]},"ards_mod":{"label":"Moderate ARDS","region":"Alveolar barrier","desc":"More extensive edema and loss of aerated lung.","micro":"Increasing shunt and heterogeneous aeration.","p":[400,16,28,9,24,1.5,10,15]},"fibrosis":{"label":"Pulmonary fibrosis","region":"Interstitium","desc":"Interstitial collagen deposition and architectural distortion.","micro":"Diffusion limitation and V/Q mismatch.","p":[400,16,24,7,22,2,5,15]},"pe":{"label":"Pulmonary embolism","region":"Pulmonary circulation","desc":"Embolic obstruction of pulmonary arterial flow; alveoli can remain ventilated.","micro":"High V/Q and increased alveolar dead space.","p":[500,10,55,7,28,2,5,15]},"pneumonia":{"label":"Lobar pneumonia","region":"Alveolar spaces","desc":"Inflammatory exudate fills alveoli in a focal region.","micro":"Low V/Q and shunt.","p":[400,16,35,9,22,2,8,15]},"neuro":{"label":"Neuromuscular pump failure","region":"Ventilatory pump","desc":"Weak respiratory muscles limit ventilation; lung tissue may be initially normal.","micro":"Hypoventilation and CO₂ retention.","p":[500,10,55,6,10,2,5,15]},"obesity":{"label":"Obesity hypoventilation syndrome","region":"Chest wall / pump","desc":"Chest wall load and impaired ventilatory drive; reduced resting lung volume.","micro":"Hypoventilation and possible basal low V/Q.","p":[400,16,30,8,18,2,8,15]},"pneumothorax":{"label":"Tension pneumothorax","region":"Pleural space","desc":"Pressurized pleural gas compresses lung and impairs venous return.","micro":"Reduced regional ventilation; obstructive shock risk.","p":[400,16,18,9,30,1,5,15]},"edema":{"label":"Cardiogenic pulmonary edema","region":"Alveolar barrier","desc":"Elevated hydrostatic pressure causes interstitial and alveolar fluid accumulation.","micro":"Low V/Q and shunt.","p":[400,16,30,8,24,2,8,15]},"cf":{"label":"Cystic fibrosis","region":"Airways","desc":"Dehydrated secretions, mucus obstruction and chronic infection.","micro":"Heterogeneous V/Q and obstruction.","p":[500,10,45,25,20,3,5,15]},"kypho":{"label":"Kyphoscoliosis","region":"Chest wall","desc":"Thoracic deformation limits chest wall expansion; parenchyma may be relatively preserved.","micro":"Hypoventilation in advanced disease.","p":[400,16,22,7,24,2,5,15]},"bronch":{"label":"Bronchiectasis","region":"Airways","desc":"Irreversibly dilated bronchi with retained secretions and inflammation.","micro":"Heterogeneous ventilation and perfusion.","p":[500,10,50,18,16,2.5,5,15]},"atelectasis":{"label":"Lobar atelectasis","region":"Alveolar spaces","desc":"Loss of aerated lung volume with collapsed alveoli.","micro":"Perfusion of poorly ventilated units causes shunt.","p":[400,16,32,8,20,2,5,15]},"flail":{"label":"Flail chest","region":"Chest wall","desc":"Unstable chest wall segment and pain impair ventilation; contusion may coexist.","micro":"Hypoventilation or regional low V/Q.","p":[400,16,34,8,26,2,5,15]},"p_htn":{"label":"Pulmonary hypertension","region":"Pulmonary circulation","desc":"Elevated pulmonary vascular resistance and right ventricular load; alveoli need not be abnormal.","micro":"Perfusion abnormalities vary with the cause.","p":[500,10,55,7,22,2,5,15]},"co_poison":{"label":"Carbon monoxide toxicity","region":"Blood / hemoglobin","desc":"CO binding reduces oxygen-carrying capacity and oxygen release; alveoli may be normal.","micro":"PaO₂ may remain normal; conventional pulse oximetry can be misleading.","p":[500,10,55,6,16,2,5,15]},"chronic_bronchitis":{"label":"Chronic bronchitis","region":"Airways","desc":"Mucus hypersecretion and airway inflammation.","micro":"Low V/Q from mucus obstruction.","p":[500,10,55,22,18,3,5,15]},"effusion":{"label":"Pleural effusion","region":"Pleural space","desc":"Pleural fluid can compress dependent lung.","micro":"Regional low V/Q or shunt.","p":[400,16,32,7,22,2,5,15]},"aspiration":{"label":"Aspiration pneumonitis","region":"Alveolar spaces","desc":"Chemical injury and inflammatory alveolar filling after aspiration.","micro":"Regional low V/Q and shunt.","p":[400,16,32,10,24,2,5,15]},"tb":{"label":"Pulmonary tuberculosis","region":"Parenchyma","desc":"Granulomatous inflammation; cavitation may occur.","micro":"Variable gas-exchange impairment depending on extent.","p":[500,10,45,8,18,2,5,15]},"cancer":{"label":"Lung cancer","region":"Parenchyma / airways","desc":"A focal mass may obstruct a bronchus or invade adjacent structures.","micro":"Gas-exchange effect depends on site and stage.","p":[500,10,45,10,18,2,5,15]},"contusion":{"label":"Pulmonary contusion","region":"Alveolar barrier","desc":"Blunt injury produces hemorrhage and edema in lung tissue.","micro":"Low V/Q and shunt.","p":[400,16,30,9,24,2,5,15]},"custom":{"label":"Custom / imported mechanics","region":"Unspecified","desc":"No disease is inferred from mechanics alone.","micro":"Gas exchange is not calculated by this anatomy model.","p":null}};
const allOptions=Array.from($('preset').options).map(o=>[o.value,o.textContent]);
function search(reset=false){const q=$('search').value.trim().toLowerCase(),prior=$('preset').value;const matches=allOptions.filter(([k,t])=>!q||[k,t,cases[k].region,cases[k].desc,cases[k].micro].join(' ').toLowerCase().includes(q));$('preset').replaceChildren();for(const [k,t] of matches){const o=document.createElement('option');o.value=k;o.textContent=t;$('preset').append(o);}$('count').textContent=matches.length+' / '+allOptions.length+' models (including custom)';$('preset').disabled=!matches.length;if(!matches.length){$('status').textContent='No matching conditions. Clear the search to restore the list.';return;}if(matches.some(([k])=>k===prior)){$('preset').value=prior;}else if(!reset){load();}}
function params(){return Object.fromEntries([['mode',$('mode').value],...keys.map(k=>[k,Number($(k).value)])]);}
function write(k,n){const e=$(k);e.value=Math.max(Number(e.min),Math.min(Number(e.max),n));}
function refresh(){const p=params(),d=cases[$('preset').value];if(!d)return;const m=window.aeroComputeMechanics(p);keys.forEach(k=>{$(k+'-v').textContent=(k==='ie'?p[k].toFixed(1):p[k])+units[k]});$('pc-row').hidden=p.mode!=='pc';$('vt-row').hidden=p.mode!=='vc';$('hold-row').hidden=p.mode!=='vc';$('name').textContent=d.label;$('location').textContent='Primary affected site: '+d.region;$('finding').textContent=d.desc;$('micro-note').textContent=d.micro;$('k-vt').textContent=m.vt.toFixed(0);$('k-pip').textContent=m.pip.toFixed(1);$('k-auto').textContent=m.auto.toFixed(2);$('k-tau').textContent=m.tau.toFixed(2);$('interpret').textContent='Expiration lasts '+m.teTau.toFixed(1)+' time constants. '+(m.teTau<3?'Incomplete passive emptying is prominent in this model.':'Passive emptying is more complete in this model.')+' '+(p.mode==='pc'?'Pressure control: delivered volume varies with mechanics and inspiratory time.':'Volume control: the required pressure varies with compliance and resistance.');$('values').replaceChildren();for(const [k,v] of [['Compliance',p.c+units.c],['Resistance',p.r+units.r],['Respiratory rate',p.rr+units.rr],['External PEEP',p.peep+units.peep],['I:E ratio','1 : '+p.ie.toFixed(1)],['Minute ventilation (modeled)',(m.vt*p.rr/1000).toFixed(2)+' L/min']]){const tr=document.createElement('tr');for(const t of [k,v]){const td=document.createElement('td');td.textContent=t;tr.append(td);}$('values').append(tr);}}
function load(){const d=cases[$('preset').value];if(!d)return;if(d.p){keys.forEach((k,i)=>write(k,d.p[i]));$('mode').value='pc';}$('status').textContent='Illustrative phenotype · independent settings';refresh();}
window.aeroOpenAnatomy=(key)=>{if(!dlg.open){$('search').value='';search(true);dlg.showModal();}if(typeof key==='string'&&cases[key]){$('preset').value=key;load();}else refresh();};
$('close').onclick=()=>dlg.close();$('search').oninput=()=>search();$('preset').onchange=load;$('mode').onchange=refresh;keys.forEach(k=>$(k).addEventListener('input',()=>{refresh();$('status').textContent='Mechanics adjusted · condition reference retained';}));
$('import').onclick=()=>{const p=window.aeroMechanicsParams();$('search').value='';search(true);keys.forEach(k=>write(k,p[k]));$('mode').value=p.mode;$('preset').value='custom';refresh();$('status').textContent='Copied current Mechanics Lab settings · independent copy';};$('mechanics').onclick=()=>{dlg.close();window.aeroOpenMechanics();};$('ask').onclick=()=>{const key=$('preset').value;if(!cases[key])return;dlg.close();window.lyraUltimateOpen();window.lyraUltimateQuick('Explain respiratory disease library '+key);};search(true);load();})();
</script>
{% endraw %}"""
DASHBOARD_HTML = DASHBOARD_HTML.replace('</body>', ANATOMY_LAB_UI + '\n</body>')
DASHBOARD_HTML = DASHBOARD_HTML.replace('    <!-- MAIN CONTENT AREA -->', '    <div class="px-6 pt-2"><button type="button" onclick="aeroOpenAnatomy()" class="px-3 py-2 rounded-xl text-xs font-bold text-pink-200 bg-pink-900/30 border border-pink-400/30">Respiratory Disease Library</button> <span class="text-xs text-slate-400 ml-2">Pathophysiology, gas exchange &amp; numerical mechanics</span></div>\n    <!-- MAIN CONTENT AREA -->', 1)

VIRTUAL_ICU_UI = r"""{% raw %}
<style>
#icu-lab{width:min(1200px,96vw);max-height:94dvh;overflow:auto;margin:auto;padding:0;border:1px solid #35536a;border-radius:18px;background:#081321;color:#dce9f4;color-scheme:dark;font:14px/1.5 system-ui}#icu-lab::backdrop{background:#020617de;backdrop-filter:blur(6px)}#icu-lab *{box-sizing:border-box}#icu-lab h2,#icu-lab h3{margin:0;color:#f1f5f9}#icu-lab button,#icu-lab select{background:#17283c;color:#e4f2fa;border:1px solid #38536b;border-radius:8px;padding:9px 13px;font:inherit;cursor:pointer}#icu-lab button:hover{border-color:#8ee4f0}#icu-lab button:disabled{opacity:.45;cursor:default}#icu-lab button:focus-visible,#icu-lab select:focus-visible{outline:2px solid #67e8f9;outline-offset:2px}.icu-header,.icu-toolbar{padding:15px 20px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;border-bottom:1px solid #283d52}.icu-toolbar{justify-content:flex-start}.icu-grid{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(300px,.8fr);gap:14px;padding:16px 20px}.icu-card{background:#101e2d;border:1px solid #263d52;border-radius:12px;padding:14px;margin-bottom:12px;min-width:0}.icu-vitals{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px}.icu-vital{border:1px solid #2c4558;border-radius:9px;padding:9px;background:#0a1724}.icu-vital b{display:block;color:#9ee8ed;font-size:25px;font-variant-numeric:tabular-nums}.icu-vital small,.icu-muted{color:#9cb0c1;font-size:12px}.icu-kicker{font-size:10px;color:#79dbe7;letter-spacing:.16em;font-weight:800}.icu-choice{display:block;width:100%;text-align:left;margin:8px 0}.icu-feedback{white-space:pre-line;padding:12px;background:#0b2633;border-radius:9px;margin:12px 0;color:#d1eef0}.icu-progress{height:5px;background:#263849;border-radius:5px;overflow:hidden;margin:10px 0}.icu-progress i{display:block;background:#5dd6e7;height:100%;transition:width .25s}.icu-evidence{white-space:pre-line;color:#e1eaf0;margin:10px 0}.icu-monitor{width:100%;background:#07131f;border-radius:8px;margin-top:10px;display:block}.icu-alert{padding:10px;background:#3d2b24;border:1px solid #7e5031;border-radius:8px;color:#ffddb1;margin-bottom:10px}#icu-log{max-height:180px;overflow:auto;padding-left:20px;color:#a9c6d7}.icu-score{font-size:18px;font-weight:700;color:#80e4e4}#icu-lab [hidden]{display:none!important}@media(max-width:850px){.icu-grid{grid-template-columns:1fr;padding:10px}.icu-header,.icu-toolbar{padding:12px}.icu-vital b{font-size:21px}}
</style>
<dialog id="icu-lab" aria-labelledby="icu-title">
<header class="icu-header"><div><div class="icu-kicker">AEROLUNG / NEXUS LAB 03</div><h2 id="icu-title">Virtual ICU · Clinical Reasoning</h2><div class="icu-muted">Fictional patients · Scripted clinical progression · Educational only</div></div><button id="icu-close" type="button">Close ×</button></header>
<div class="icu-toolbar"><label for="icu-case">Patient case</label><select id="icu-case"></select><button type="button" id="icu-restart">Restart case</button><button type="button" id="icu-export">Export case review</button><button type="button" id="icu-lyra">Ask Lyra about the concept</button></div>
<div class="icu-grid"><main><section class="icu-card"><div class="icu-kicker" id="icu-stage"></div><h3 id="icu-patient"></h3><p id="icu-story"></p><div class="icu-vitals" id="icu-vitals"></div><svg id="icu-monitor" class="icu-monitor" viewBox="0 0 600 155" role="img" aria-label="Trend in scripted oxygen saturation by completed stage"></svg><p class="icu-muted">Stage trend: illustrative SpO₂ snapshots, not a live monitor or a response model.</p></section><section class="icu-card"><h3>Investigations &amp; observations</h3><div class="icu-evidence" id="icu-evidence"></div><p id="icu-alert" class="icu-alert" hidden></p></section></main><aside><section class="icu-card"><div class="icu-kicker">DECISION STATION</div><div class="icu-score" id="icu-score"></div><div class="icu-progress"><i id="icu-progress"></i></div><h3 id="icu-question"></h3><div id="icu-options"></div><div id="icu-feedback" role="status" class="icu-feedback" hidden></div><button type="button" id="icu-next" disabled>Advance to next stage →</button><button type="button" id="icu-atlas" hidden>Review in disease library</button></section><section class="icu-card"><h3>Case journal</h3><ol id="icu-log"></ol><small class="icu-muted">Progress is kept only while this dashboard is open. Export a review to keep a local copy. This tool does not use or accept real patient records.</small></section></aside></div></dialog>
<script>
(function(){'use strict';const $=s=>document.getElementById('icu-'+s),dlg=$('lab');
// Deliberately scripted values and answers; no treatment-effect predictions.
const cases=[{"title":"Sudden wheeze","patient":"Patient A · adult, acute dyspnea","atlas":"asthma","topic":"airway resistance","stages":[{"story":"A patient with episodic wheeze presents with severe breathlessness.","v":[124,90,32,"148/84",37.0,32],"evidence":"Diffuse expiratory wheeze; prolonged expiration. ABG: pH 7.47, PaCO₂ 32 mmHg.","q":"Which mechanism primarily explains the prolonged expiration?","options":["Reduced airway resistance","Increased airway resistance","Increased pulmonary blood flow"],"answer":1,"why":"Bronchoconstriction increases airway resistance and prolongs expiratory emptying.","alert":""},{"story":"A later scripted observation shows fatigue and less audible wheeze.","v":[132,87,24,"138/78",37.1,52],"evidence":"ABG: pH 7.26, PaCO₂ 52 mmHg. Work of breathing remains high.","q":"What is the significance of rising PaCO₂ in this context?","options":["It proves recovery","It is an expected marker of better gas exchange","It raises concern for ventilatory failure"],"answer":2,"why":"Rising CO₂ with fatigue in severe asthma is concerning for inadequate ventilation, not recovery.","alert":"Emergency pattern in this fictional scenario: seek immediate qualified clinical assessment in real life."}]},{"title":"Bilateral infiltrates","patient":"Patient B · adult, recent systemic infection","atlas":"ards","topic":"ARDS","stages":[{"story":"A patient develops acute hypoxemia following a severe infection.","v":[118,84,30,"102/64",38.8,34],"evidence":"Bilateral opacities. PaO₂ 56 mmHg on FiO₂ 0.60; no dominant cardiac explanation provided.","q":"What does the P/F ratio approximately equal?","options":["93 mmHg","336 mmHg","56 mmHg"],"answer":0,"why":"56 divided by 0.60 is about 93 mmHg. The ratio describes oxygenation impairment; ARDS diagnosis also requires clinical criteria.","alert":""},{"story":"A subsequent ventilator snapshot is available.","v":[111,87,26,"105/67",38.3,47],"evidence":"Peak pressure 36, plateau 31, PEEP 10 cmH₂O; fixed tidal volume.","q":"Which finding suggests a prominent elastic load?","options":["High heart rate alone","High plateau pressure relative to PEEP","Low body temperature"],"answer":1,"why":"Elevated plateau minus PEEP at a given tidal volume suggests reduced respiratory-system compliance.","alert":""}]},{"title":"Persistent expiratory flow","patient":"Patient C · adult, chronic obstructive disease","atlas":"emphysema","topic":"auto-PEEP","stages":[{"story":"A patient with chronic airflow limitation has prolonged expiration.","v":[108,89,26,"136/82",37.2,58],"evidence":"Flow-time waveform: expiratory flow does not return to zero before the next breath.","q":"What does the waveform suggest?","options":["Air trapping and incomplete emptying","Normal completion of expiration","Isolated diffusion limitation"],"answer":0,"why":"Incomplete expiratory emptying can produce dynamic hyperinflation and intrinsic PEEP.","alert":""},{"story":"A second scripted snapshot includes arterial blood gas results.","v":[104,90,24,"130/80",37.1,62],"evidence":"ABG: pH 7.31, PaCO₂ 62 mmHg, HCO₃⁻ 30 mmol/L.","q":"Which acid–base process is most evident?","options":["Primary metabolic alkalosis only","Respiratory acidosis with increased bicarbonate","Primary respiratory alkalosis"],"answer":1,"why":"Elevated PaCO₂ with acidemia indicates respiratory acidosis; bicarbonate elevation suggests compensation or a mixed process.","alert":""}]},{"title":"Acute pleural pressure","patient":"Patient D · adult, sudden deterioration","atlas":"pneumothorax","topic":"tension pneumothorax","stages":[{"story":"A ventilated fictional patient suddenly deteriorates.","v":[138,79,32,"76/42",37.0,46],"evidence":"Unilateral reduced breath sounds, sudden hypotension and rising airway pressures.","q":"Which mechanism is most concerning?","options":["Normal physiologic dead space","A pure chronic diffusion disorder","Pressurized pleural gas with impaired venous return"],"answer":2,"why":"Tension pneumothorax may compress the lung and obstruct venous return; this is an emergency pattern.","alert":"Emergency pattern in this fictional scenario: seek immediate qualified clinical assessment in real life."},{"story":"The teaching scenario pauses for immediate escalation. A separate follow-up snapshot is displayed.","v":[122,84,28,"88/53",37.0,44],"evidence":"The model illustrates pleural compression; no treatment effect is simulated.","q":"Where is the abnormal gas in a pneumothorax?","options":["Pleural space","Inside normal alveolar capillaries","Inside the pericardial sac"],"answer":0,"why":"A pneumothorax is air in the pleural space, outside the lung parenchyma.","alert":"Emergency pattern in this fictional scenario: seek immediate qualified clinical assessment in real life."}]},{"title":"Sudden perfusion mismatch","patient":"Patient E · adult, acute dyspnea","atlas":"pe","topic":"dead space","stages":[{"story":"Abrupt breathlessness follows a period of immobility.","v":[128,88,30,"96/62",37.0,31],"evidence":"Tachycardia, pleuritic symptoms; reduced end-tidal CO₂. The case suggests impaired pulmonary perfusion.","q":"Which gas-exchange pattern is most characteristic of an obstructed perfused vessel?","options":["Perfusion without ventilation","Ventilation without adequate perfusion","Uniformly reduced airway caliber"],"answer":1,"why":"Pulmonary vascular obstruction increases alveolar dead space: ventilation without sufficient perfusion.","alert":"Emergency pattern in this fictional scenario: seek immediate qualified clinical assessment in real life."},{"story":"A later scripted snapshot includes signs of cardiovascular strain.","v":[135,86,32,"85/53",37.0,30],"evidence":"Bedside echo clue: right ventricular strain.","q":"Which ventricle is directly exposed to increased pulmonary vascular afterload?","options":["Left atrium","Left ventricle","Right ventricle"],"answer":2,"why":"An acute rise in pulmonary vascular resistance increases right ventricular afterload.","alert":"Emergency pattern in this fictional scenario: seek immediate qualified clinical assessment in real life."}]},{"title":"Focal consolidation","patient":"Patient F · adult, fever and cough","atlas":"pneumonia","topic":"shunt","stages":[{"story":"Fever, cough and focal crackles are present.","v":[113,89,27,"116/70",39.0,33],"evidence":"Chest image description: focal lobar airspace opacity.","q":"What primarily occupies alveolar spaces in typical consolidation?","options":["Inflammatory exudate","Normal ambient air only","Pleural gas"],"answer":0,"why":"Inflammatory exudate replaces air in consolidated alveoli.","alert":""},{"story":"A subsequent fictional measurement shows persistent oxygenation impairment.","v":[110,88,28,"112/68",38.7,36],"evidence":"Perfusion of a poorly ventilated lobe continues.","q":"Which mechanism best explains this?","options":["Isolated high V/Q","Low V/Q or intrapulmonary shunt","Normal ventilation-perfusion matching"],"answer":1,"why":"Perfusion of inadequately ventilated regions produces low V/Q or shunt.","alert":""}]},{"title":"Pump weakness","patient":"Patient G · adult, progressive weakness","atlas":"neuro","topic":"alveolar ventilation","stages":[{"story":"The patient has weak cough and shallow breathing.","v":[99,91,12,"122/75",36.9,56],"evidence":"No focal infiltrate described. ABG: pH 7.30, PaCO₂ 56 mmHg.","q":"Which mechanism best explains CO₂ retention?","options":["Increased alveolar ventilation","Isolated excessive pulmonary perfusion","Inadequate alveolar ventilation"],"answer":2,"why":"Weak ventilatory muscles may reduce effective alveolar ventilation and cause CO₂ retention.","alert":""},{"story":"A later observation shows smaller breaths despite a similar respiratory rate.","v":[105,89,13,"119/73",36.9,61],"evidence":"Tidal volume falls while dead-space volume is assumed unchanged.","q":"What happens to effective alveolar ventilation?","options":["It falls","It must rise","It is independent of tidal volume"],"answer":0,"why":"Alveolar ventilation depends on (VT − dead space) × respiratory rate.","alert":""}]},{"title":"Smoke exposure","patient":"Patient H · adult, enclosed-space smoke exposure","atlas":"co_poison","topic":"carbon monoxide and oxygen content","stages":[{"story":"A fictional patient presents with headache and confusion after smoke exposure.","v":[116,98,24,"126/76",37.0,36],"evidence":"Conventional pulse oximetry appears normal. CO exposure is suspected.","q":"Which measurement is most directly informative about carboxyhemoglobin?","options":["Conventional pulse oximetry alone","Co-oximetry","Respiratory rate alone"],"answer":1,"why":"Co-oximetry can distinguish carboxyhemoglobin; ordinary pulse oximetry may be falsely reassuring.","alert":""},{"story":"A scripted arterial sample shows a normal dissolved oxygen tension.","v":[110,98,22,"125/75",37.0,37],"evidence":"PaO₂ 95 mmHg; carboxyhemoglobin elevated in the teaching case.","q":"Why can oxygen delivery still be impaired?","options":["PaO₂ is identical to hemoglobin oxygen content","CO increases normal oxygen unloading","CO reduces functional oxygen-carrying capacity"],"answer":2,"why":"PaO₂ measures dissolved oxygen tension, not total oxygen content; CO compromises hemoglobin-mediated oxygen transport.","alert":""}]}];
let selected=0,stage=0,points=0,answered=false,finished=false,log=[];
const units=[' bpm','%',' /min',' mmHg',' °C',' mmHg'],labels=['Heart rate','SpO₂','Respiratory rate','BP','Temperature','PaCO₂'];
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function svg(tag,attrs,text){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));if(text)n.textContent=text;return n;}
function trend(){const chart=$('monitor');chart.replaceChildren();for(const val of [70,80,90,100]){const y=124-(val-70)*3.2;chart.append(svg('line',{x1:42,x2:575,y1:y,y2:y,stroke:'#294153'}),svg('text',{x:32,y:y+4,fill:'#a5bbce','text-anchor':'end','font-size':11},String(val)));}const stages=cases[selected].stages,coords=stages.slice(0,stage+1).map((s,i)=>[70+i*470/Math.max(1,stages.length-1),124-(s.v[1]-70)*3.2]);chart.append(svg('text',{x:42,y:16,fill:'#8be7e8','font-size':12},'SpO₂ by stage (%)'));if(coords.length>1)chart.append(svg('polyline',{points:coords.map(p=>p.join(',')).join(' '),fill:'none',stroke:'#5eead4','stroke-width':3}));coords.forEach(([x,y],i)=>chart.append(svg('circle',{cx:x,cy:y,r:4,fill:'#5eead4'}),svg('text',{x,y:145,fill:'#9cb0c1','text-anchor':'middle','font-size':11},'Stage '+(i+1))));}
function render(){const c=cases[selected],s=c.stages[stage];$('patient').textContent=c.patient;$('stage').textContent='STAGE '+(stage+1)+' / '+c.stages.length;$('story').textContent=s.story;$('evidence').textContent=s.evidence;$('alert').hidden=!s.alert;$('alert').textContent=s.alert||'';$('vitals').replaceChildren();s.v.forEach((v,i)=>{const n=el('div',undefined,'icu-vital');n.append(el('small',labels[i]),el('b',String(v)),el('small',units[i].trim()));$('vitals').append(n);});trend();$('score').textContent=points+' / '+c.stages.length+' correct';$('progress').style.width=(log.length/c.stages.length*100)+'%';$('question').textContent=finished?'Case complete — review your reasoning':s.q;$('options').replaceChildren();$('feedback').hidden=!answered;$('feedback').textContent=answered?log[log.length-1].feedback:'';$('next').disabled=!answered||finished;$('next').textContent=stage===c.stages.length-1?'Finish case':'Advance to next stage →';$('atlas').hidden=!finished;if(!finished){s.options.forEach((opt,i)=>{const b=el('button',opt,'icu-choice');b.type='button';b.disabled=answered;b.onclick=()=>choose(i);$('options').append(b);});}else{$('options').append(el('p','Final score: '+points+' of '+c.stages.length+'. Review the explanations in your journal or export the case.'));}$('log').replaceChildren();log.forEach(x=>{const n=el('li',(x.correct?'Correct: ':'Review: ')+x.choice+' — '+x.feedback);$('log').append(n);});}
function choose(i){if(answered||finished)return;const s=cases[selected].stages[stage],correct=i===s.answer;points+=Number(correct);log.push({stage:stage+1,choice:s.options[i],correct,feedback:(correct?'Correct. ':'Not the best interpretation. ')+s.why});answered=true;render();}
function reset(){stage=0;points=0;answered=false;finished=false;log=[];render();}
cases.forEach((c,i)=>{const opt=el('option','Case '+String(i+1).padStart(2,'0')+' · '+c.title);opt.value=i;$('case').append(opt);});$('case').onchange=()=>{selected=Number($('case').value);reset();};$('restart').onclick=reset;$('close').onclick=()=>dlg.close();$('next').onclick=()=>{if(!answered||finished)return;if(stage===cases[selected].stages.length-1){finished=true;}else{stage++;answered=false;}render();};$('export').onclick=()=>{const c=cases[selected],data={title:c.title,patient:c.patient,synthetic:true,completed:finished,score:points,max_score:c.stages.length,decisions:log};const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='aerolung-icu-review.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};$('lyra').onclick=()=>{const concept=cases[selected].topic;dlg.close();window.lyraUltimateOpen();window.lyraUltimateQuick('Explain '+concept+' in respiratory physiology');};$('atlas').onclick=()=>{dlg.close();window.aeroOpenAnatomy(cases[selected].atlas);};window.aeroOpenICU=()=>{if(!dlg.open){dlg.showModal();render();}};reset();})();
</script>

{% endraw %}"""
DASHBOARD_HTML = DASHBOARD_HTML.replace('</body>', VIRTUAL_ICU_UI + '\n</body>')
DASHBOARD_HTML = DASHBOARD_HTML.replace('    <!-- MAIN CONTENT AREA -->', '    <div class="px-6 pt-2"><button type="button" onclick="aeroOpenICU()" class="px-4 py-2 rounded-xl text-xs font-bold text-cyan-100 bg-cyan-900/40 border border-cyan-400/40">✚ Virtual ICU</button> <span class="text-xs text-slate-400 ml-2">Case-based patient monitoring and clinical reasoning</span></div>\n    <!-- MAIN CONTENT AREA -->', 1)

@app.route('/api/nexus/history')
def nexus_history():
    if not _login_required(): return {'error':'authentication_required'}, 401
    conn=sqlite3.connect(DB_NAME); conn.row_factory=sqlite3.Row
    rows=conn.execute("SELECT * FROM simulation_history WHERE user_id=? ORDER BY id DESC LIMIT 100",(session['user_id'],)).fetchall(); conn.close()
    history=[dict(r) for r in rows]; recent=history[:20]
    comps=[r['compliance'] for r in recent if r['compliance'] is not None]
    pfs=[r['pao2']/(r['fio2']/100.0) for r in recent if r['fio2'] and r['fio2']>0 and r['pao2'] is not None]
    return {'history':history[:20],'stats':{'total':len(history),'avg_compliance':sum(comps)/len(comps) if comps else None,'avg_pf':sum(pfs)/len(pfs) if pfs else None}}

@app.route('/api/nexus/export')
def nexus_export():
    if not _login_required(): return {'error':'authentication_required'}, 401
    import io,csv
    fmt=request.args.get('format','json').lower(); conn=sqlite3.connect(DB_NAME); conn.row_factory=sqlite3.Row
    rows=[dict(r) for r in conn.execute("SELECT * FROM simulation_history WHERE user_id=? ORDER BY id DESC",(session['user_id'],)).fetchall()]; conn.close(); _audit('EXPORT_HISTORY',fmt)
    if fmt=='csv':
        out=io.StringIO(); fields=list(rows[0].keys()) if rows else ['message']; w=csv.DictWriter(out,fieldnames=fields); w.writeheader(); w.writerows(rows if rows else [{'message':'No simulation history'}])
        from flask import Response
        return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=aerolung_simulation_history.csv'})
    from flask import Response
    return Response(json.dumps(rows,indent=2),mimetype='application/json',headers={'Content-Disposition':'attachment; filename=aerolung_simulation_history.json'})

@app.route('/api/nexus/clear',methods=['POST'])
def nexus_clear():
    if not _login_required(): return {'error':'authentication_required'}, 401
    conn=sqlite3.connect(DB_NAME); conn.execute("DELETE FROM simulation_history WHERE user_id=?",(session['user_id'],)); conn.commit(); conn.close(); _audit('CLEAR_HISTORY'); return {'ok':True}



# NEXUS v3 journal API
@app.route('/api/nexus/journal', methods=['GET','POST','DELETE'])
def nexus3_journal():
    if 'user_id' not in session: return {'error':'authentication_required'}, 401
    uid=session['user_id']; conn=sqlite3.connect(DB_NAME); conn.row_factory=sqlite3.Row
    try:
        if request.method=='POST':
            data=request.get_json(silent=True) or {}
            title=(data.get('title') or 'Untitled Case').strip()[:120]
            note=(data.get('note') or '').strip()[:5000]
            tag=(data.get('tag') or 'learning').strip()[:50]
            conn.execute('INSERT INTO case_journal(user_id,title,note,tag) VALUES(?,?,?,?)',(uid,title,note,tag)); conn.commit(); return {'ok':True}
        if request.method=='DELETE':
            conn.execute('DELETE FROM case_journal WHERE user_id=?',(uid,)); conn.commit(); return {'ok':True}
        rows=[dict(r) for r in conn.execute('SELECT * FROM case_journal WHERE user_id=? ORDER BY id DESC LIMIT 50',(uid,)).fetchall()]
        return {'journal':rows}
    finally: conn.close()

@app.route('/api/nexus/mission-pack')
def nexus3_mission_pack():
    if 'user_id' not in session: return {'error':'authentication_required'}, 401
    return {'missions':NEXUS3_SCENARIOS,'education_only':True}


# FINAL RELEASE — new visual shell, examinations, research.
FINAL_SKIN = "<style>\n:root{--f-bg:#0c1018;--f-panel:#151b25;--f-line:#2b3543;--f-text:#f0f4fa;--f-muted:#9daec0;--f-accent:#5be0c6;--f-side:246px;color-scheme:dark}\nbody{background:var(--f-bg)!important;color:var(--f-text);font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif!important;overflow-x:hidden} .living-lung{display:none!important} .glass-panel{background:var(--f-panel)!important;backdrop-filter:none!important;border:1px solid var(--f-line)!important;box-shadow:none!important;border-radius:16px!important}.glass-input{background:#0d131c!important;border:1px solid #344153!important;border-radius:9px!important;color:var(--f-text)!important}.glass-input:focus{border-color:var(--f-accent)!important;box-shadow:0 0 0 3px #5be0c619!important} .glow-cyan{box-shadow:none!important} button,a,input,select,textarea{outline-offset:4px}button:focus-visible,a:focus-visible{outline:2px solid var(--f-accent)} button{cursor:pointer} button:disabled{opacity:.45;cursor:not-allowed} .f-shell{min-height:100vh;display:grid;grid-template-columns:var(--f-side) minmax(0,1fr)}.f-sidebar{background:#101620;border-right:1px solid var(--f-line);position:sticky;top:0;align-self:start;height:100vh;display:flex;flex-direction:column;padding:24px 14px;overflow:auto;z-index:35}.f-brand{display:flex;align-items:center;gap:12px;padding:0 10px 27px}.f-mark{height:40px;width:40px;border-radius:12px;background:#5be0c6;color:#08241e;display:grid;place-items:center;flex:none}.f-mark svg{width:26px;height:26px}.f-brand strong{font-size:20px;font-weight:750;letter-spacing:-.06em;display:block;line-height:1.15}.f-brand small{font-size:10px;color:var(--f-muted);letter-spacing:.07em}.f-group{font-size:10px;color:#7e90a6;font-weight:700;letter-spacing:.12em;text-transform:uppercase;padding:20px 12px 7px}.f-nav{display:flex;align-items:center;gap:10px;padding:11px 12px;width:100%;border:1px solid transparent;border-radius:9px;text-align:left;font-size:13px;color:#b8c6d5;background:transparent;line-height:1.4;min-height:43px}.f-nav svg{width:19px;height:19px;flex:none;stroke:currentColor;stroke-width:1.65;fill:none;stroke-linecap:round;stroke-linejoin:round}.f-nav:hover{background:#202b39;color:#fff}.f-nav.active{color:#9cf5e3;background:#1b3939;border-color:#2e5555;font-weight:650}.f-nav .f-new{margin-left:auto;font-size:9px;color:#7bdac8}.f-sidefoot{margin-top:auto;padding:22px 10px 0;font-size:10px;color:var(--f-muted);line-height:1.7}.f-main{min-width:0}.f-top{position:sticky;top:0;background:#0d131def;border-bottom:1px solid var(--f-line);z-index:30;padding:14px 28px;display:flex;align-items:center;justify-content:space-between;gap:16px;backdrop-filter:blur(16px)}.f-crumb{font-size:12px;color:#a8b7c9}.f-crumb strong{color:#edf5fa}.f-top-actions{display:flex;align-items:center;gap:12px}.f-mobile{display:none}.f-top-link{color:#a9bacd;font-size:12px;text-decoration:none}.f-online{font-size:11px;font-weight:650;color:#9ae8d5;border:1px solid #31574f;border-radius:999px;padding:5px 9px;white-space:nowrap}.f-content{padding:28px clamp(14px,2.7vw,38px) 70px;max-width:1700px;margin:0 auto;width:100%;box-sizing:border-box}.f-intro{margin-bottom:25px;display:flex;justify-content:space-between;gap:20px;align-items:flex-end}.f-kicker{font-size:10px;letter-spacing:.14em;font-weight:750;color:#79dccc;margin-bottom:8px}.f-intro h1,.f-hero h2{font-size:clamp(27px,3vw,39px);font-weight:720;line-height:1.15;letter-spacing:-.045em;margin:0;color:#f6f8fc}.f-intro p,.f-hero p,.f-card p{color:var(--f-muted);font-size:13px;line-height:1.65;margin:8px 0}.f-intro p{max-width:650px}.f-primary,.f-secondary{font:inherit;font-size:12px;font-weight:650;line-height:1.3;padding:10px 14px;border-radius:9px;border:1px solid #3c4b5a;display:inline-flex;justify-content:center;align-items:center;gap:7px;text-decoration:none}.f-primary{background:#5be0c6;border-color:#5be0c6;color:#092721}.f-primary:hover{background:#8cf4e2}.f-secondary{background:#1d2935;color:#e2eaf3}.f-secondary:hover{background:#29394a}.f-tag{font-size:10px;color:#a5ecd9;border:1px solid #365d55;border-radius:7px;padding:6px 9px;white-space:nowrap}.f-hero{background:#17252e;border:1px solid #314751;border-radius:16px;padding:24px;display:flex;align-items:flex-start;justify-content:space-between;gap:16px}.f-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.f-card{background:var(--f-panel);border:1px solid var(--f-line);border-radius:15px;padding:20px;min-width:0}.f-card h3{font-size:17px;font-weight:680;color:var(--f-text);margin:0 0 8px}.final-module{display:grid;gap:17px}.final-module.hidden,[hidden]{display:none!important}.f-fields{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:16px 0}.f-fields label,.f-label{font-size:11px;color:#aab9cb;font-weight:650;display:block}.f-fields select,.f-fields input,.f-label select{display:block;width:100%;padding:10px 9px;margin-top:5px;background:#0d131d;border:1px solid #354252;color:var(--f-text);border-radius:8px;min-width:0;font-size:13px;box-sizing:border-box}.f-stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;margin:14px 0}.f-stat{background:#0e151f;border:1px solid #293746;padding:12px;border-radius:10px;overflow-wrap:anywhere}.f-stat small{display:block;font-size:11px;color:var(--f-muted)}.f-stat strong{display:block;font-size:25px;font-weight:650;color:#9cf5e3;letter-spacing:-.04em;font-variant-numeric:tabular-nums}.f-line{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:8px 0 16px}.f-options{display:grid;gap:10px;margin:15px 0}.f-option{background:#101822;border:1px solid #354253;border-radius:10px;color:#e2eaf3;text-align:left;padding:13px 16px;font-size:13px;line-height:1.6}.f-option:hover,.f-option[aria-pressed=true]{border-color:#5be0c6;background:#1a3737}.f-note{border-left:3px solid #5be0c6;background:#111f28;padding:13px 16px;border-radius:6px;color:#d6e6ee;font-size:13px;line-height:1.6;margin:12px 0;white-space:pre-wrap}.f-review-item{padding:14px 0;border-bottom:1px solid #2a3542;font-size:13px;line-height:1.6}.f-review-item p{margin:4px 0}.f-good{color:#85e5bd}.f-bad{color:#ffb3b3}.f-card progress{display:block;width:100%;height:6px;accent-color:#5be0c6;margin-bottom:18px}.f-check{display:flex;gap:9px;align-items:flex-start;font-size:13px;margin:10px 0;color:#d6e2ed}.f-scroll{max-height:290px;overflow:auto;margin-top:16px}.f-scroll table{width:100%;border-collapse:collapse;font-size:12px;text-align:right}.f-scroll th,.f-scroll td{padding:9px;border-bottom:1px solid #293746;white-space:nowrap}.f-scroll th{background:#1c2834;color:#adc2d3;position:sticky;top:0}.f-scroll th:first-child,.f-scroll td:first-child{text-align:left}#rs-plot{width:100%;background:#101823;border:1px solid #2b3845;border-radius:10px;max-height:380px}#lyra-ultimate-launcher{background:#5be0c6!important;color:#0a2a25!important;border-radius:11px!important;box-shadow:0 6px 24px #0006!important;bottom:18px!important;right:18px!important;letter-spacing:.03em!important}#advanced-tools-fab{bottom:75px!important}#lyra-ultimate-card,#al-mechanics,#an-lab,#icu-lab{background:#101722!important;border-color:#384655!important}#lyra-ultimate-orb,.siri-orb{background:radial-gradient(circle at 35% 30%,#dcfff7,#65d9c6 35%,#256864 67%,#102431)!important;box-shadow:0 0 20px #5be0c633!important}.workspace-section .glass-panel h2,.workspace-section .glass-panel h3{text-transform:none;letter-spacing:.025em}.workspace-section .glass-panel .text-xs{font-size:12px}.workspace-section button.bg-cyan-600{background:#237d70;color:white}.f-login{min-height:100vh;display:grid;grid-template-columns:1.1fr 1fr;align-items:stretch;width:100%}.f-login-left{background:#14262d;padding:clamp(32px,7vw,110px);display:flex;flex-direction:column;justify-content:center;border-right:1px solid #334b52}.f-login-left h1{font-size:clamp(40px,5vw,72px);letter-spacing:-.06em;line-height:1.04;font-weight:740;max-width:600px;margin:20px 0}.f-login-left p{color:#b0c7d0;line-height:1.7;font-size:16px;max-width:470px}.f-login-right{display:grid;place-items:center;padding:35px}.f-login-form{width:min(100%,400px)}.f-login-form h2{font-size:28px;font-weight:700;letter-spacing:-.04em}.f-login-form label{display:block;margin:18px 0 6px;font-size:12px;color:#c2cfdb;font-weight:650}.f-login-form input{display:block;width:100%;padding:12px;box-sizing:border-box}.f-login-form button{width:100%;margin-top:24px}.f-login-form p{color:var(--f-muted);font-size:13px;line-height:1.6}.f-warning{color:#ffb5b5;background:#43252d;padding:10px;border-radius:8px;margin:10px 0}.f-content .workspace-section>div{min-width:0}@media(max-width:1000px){.f-shell{grid-template-columns:205px minmax(0,1fr)}.f-top{padding:12px 18px}.f-top-actions{gap:8px}.f-intro{align-items:flex-start}.f-grid{grid-template-columns:1fr}.f-top .f-clock{display:none}}@media(max-width:720px){.f-shell{display:block}.f-sidebar{display:none;position:fixed;top:0;left:0;width:min(280px,85vw);height:100dvh;box-shadow:0 0 0 100vmax #0009;z-index:44}.f-sidebar.f-open{display:flex}.f-mobile{display:inline-flex}.f-top{gap:9px;padding:10px 12px}.f-top-actions .f-online,.f-top-actions .f-clock{display:none}.f-intro{display:block}.f-intro .f-primary{margin-top:8px}.f-hero{display:block;padding:18px}.f-hero .f-tag{display:inline-block;margin-top:8px}.f-fields{grid-template-columns:1fr 1fr}.f-card{padding:15px}.f-login{display:block}.f-login-left{padding:28px;border-right:0}.f-login-left h1{font-size:34px}.f-login-left p{font-size:13px}.f-login-right{padding:28px}.f-brand{padding-bottom:12px}}@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms!important;transition-duration:.01ms!important}}\n.f-top .f-mobile{display:none}.f-top .f-clock{white-space:nowrap}.f-top .f-clock #clock-day,.f-top .f-clock #clock-date{font-size:10px}.f-intro[hidden]{display:none!important} @media(max-width:720px){.f-top .f-mobile{display:inline-flex}.f-top{flex-wrap:wrap}.f-top-actions{flex-wrap:wrap}.f-crumb{font-size:11px}.f-top-actions .f-top-link{font-size:11px}.f-sidefoot{padding-bottom:20px}}\n</style>\n"
FINAL_HEADER = '<div class="f-shell"><aside class="f-sidebar" id="final-sidebar" aria-label="Main navigation"><div class="f-brand"><span class="f-mark"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17h6l5-11 5 20 4-9h6"/></svg></span><div><strong>AeroLung</strong><small>RESPIRATORY STUDIO</small></div></div><div class="f-group">Workspace</div><button type="button" id="tab-dashboard" class="f-nav workspace-tab active" onclick="aeroNav(\'dashboard\')"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg><span>Simulation workspace</span></button><button type="button" id="tab-analytics" class="f-nav workspace-tab " onclick="aeroNav(\'analytics\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12h5l3-7 4 14 3-7h5"/></svg><span>Telemetry &amp; ABG</span></button><button type="button"  class="f-nav  " onclick="aeroModule(\'mechanics\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 17c3 0 4-12 8-12s5 14 10 12M3 21h18"/></svg><span>Mechanics lab</span></button><button type="button" id="tab-history" class="f-nav workspace-tab " onclick="aeroNav(\'history\')"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg><span>Simulation history</span></button><div class="f-group">Clinical</div><button type="button"  class="f-nav  " onclick="aeroModule(\'disease\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h12a3 3 0 0 1 3 3v13H7a3 3 0 0 1-3-3zM7 8h8M7 12h8M7 16h5"/></svg><span>Disease library</span></button><button type="button"  class="f-nav  " onclick="aeroModule(\'icu\')"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M12 8v8M8 12h8"/></svg><span>Virtual ICU</span></button><button type="button" id="tab-protocols" class="f-nav workspace-tab " onclick="aeroNav(\'protocols\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11zM9 12l2 2 4-4"/></svg><span>Clinical protocols</span></button><div class="f-group">Learning &amp; discovery</div><button type="button" id="tab-academy" class="f-nav workspace-tab " onclick="aeroNav(\'academy\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 8l10-5 10 5-10 5zM6 10v7l6 3 6-3v-7M22 8v7"/></svg><span>Examination academy</span></button><button type="button" id="tab-research" class="f-nav workspace-tab " onclick="aeroNav(\'research\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 3h6M10 3v7l-6 9a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2l-6-9V3M7 16h10"/></svg><span>Research lab</span></button><div class="f-group">Assistant &amp; utilities</div><button type="button"  class="f-nav  " onclick="aeroModule(\'lyra\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2l2.8 7.2L22 12l-7.2 2.8L12 22l-2.8-7.2L2 12l7.2-2.8z"/></svg><span>Lyra assistant</span></button><button type="button"  class="f-nav  " onclick="aeroModule(\'tools\')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 6a5 5 0 0 0-6 6l-5 5 4 4 5-5a5 5 0 0 0 6-6l-4 4-4-4z"/></svg><span>Advanced tools</span></button><div class="f-sidefoot">AEROLUNG / FINAL RELEASE<br>Educational simulation, not clinical care.</div></aside><div class="f-main"><header class="f-top"><div class="f-top-actions"><button type="button" id="f-menu" class="f-secondary f-mobile" aria-label="Toggle navigation" aria-expanded="false">Menu</button><div class="f-crumb">Workspace / <strong id="f-current">Simulation workspace</strong></div></div><div class="f-top-actions"><span class="f-online">● Simulation mode</span><div class="f-clock text-right"><div id="clock-time" class="font-mono text-xs">00:00:00</div><div class="text-[10px] text-slate-400"><span id="clock-day"></span> <span id="clock-date"></span></div></div><select class="glass-input text-xs p-2" aria-label="Legacy content language" onchange="changeLanguage(this.value)"><option value="en">EN</option><option value="es">ES</option><option value="fr">FR</option></select><a class="f-top-link" href="/settings">Settings</a><a class="f-top-link" href="/logout">Sign out</a></div></header>'
FINAL_INTRO = '<div class="f-intro"><div><div class="f-kicker">RESPIRATORY SIMULATION / WORKSPACE</div><h1>Clinical workspace</h1><p>Explore pulmonary physiology, respiratory mechanics and fictional patient scenarios in one integrated learning environment.</p></div><button type="button" class="f-primary" onclick="lyraUltimateOpen()">✦ Ask Lyra</button></div>'
FINAL_ACADEMY = '<section id="section-academy" class="workspace-section hidden final-module" aria-label="Clinical examination academy">\n <div class="f-hero"><div><div class="f-kicker">LEARNING / EXAMINATION ACADEMY</div><h2>Train your clinical reasoning.</h2><p>Original respiratory questions and self-assessed OSCE stations. No API required.</p></div><div class="f-tag">EDUCATIONAL ONLY</div></div>\n <div class="f-grid"><div class="f-card"><h3>Question bank</h3><p>Choose a format, topic and difficulty. Exam mode hides answers until submission.</p><div class="f-fields"><label>Format<select id="ex-mode"><option value="practice">Tutor practice</option><option value="exam">Timed examination</option></select></label><label>Topic<select id="ex-topic"><option value="all">All topics</option><option>Physiology</option><option>ABG</option><option>Pathology</option><option>Mechanics</option></select></label><label>Difficulty<select id="ex-level"><option value="all">All levels</option><option>Foundation</option><option>Advanced</option></select></label><label>Questions<select id="ex-count"><option>5</option><option selected>10</option><option>20</option><option value="all">All available</option></select></label></div><button class="f-primary" id="ex-start">Start session</button><p id="ex-available" role="status"></p></div><div class="f-card"><h3>Your performance</h3><div class="f-stats" id="ex-stats"></div><p>Stored locally in this browser for your signed-in account. Not official examination results.</p><button class="f-secondary" id="ex-export">Export results</button> <button class="f-secondary" id="ex-clear">Clear results</button></div></div>\n <div class="f-card" id="ex-session" hidden><div class="f-line"><b id="ex-progress"></b><span id="ex-timer" class="f-tag"></span></div><progress id="ex-bar" value="0" max="1"></progress><h3 id="ex-question"></h3><div id="ex-options" class="f-options"></div><div id="ex-feedback" class="f-note" role="status" hidden></div><div class="f-line"><button class="f-secondary" id="ex-prev">Previous</button><button class="f-primary" id="ex-next">Next</button><button class="f-secondary" id="ex-finish">Finish session</button></div></div>\n <div class="f-card" id="ex-review" hidden><div class="f-line"><h3>Session review</h3><button class="f-secondary" id="ex-tutor">Ask Lyra to revise missed topics</button></div><div id="ex-summary"></div><div id="ex-review-list"></div></div>\n <div class="f-card"><div class="f-kicker">PRACTICAL SKILLS</div><h3>OSCE station room</h3><p>Read the fictional station brief, rehearse your answer aloud, then use the checklist to self-assess. No automatic clinical competency assessment.</p><div class="f-fields"><label>Station<select id="os-select"></select></label><label>Time (minutes)<select id="os-min"><option>3</option><option selected>5</option><option>8</option></select></label></div><div class="f-note" id="os-brief"></div><div class="f-line"><button class="f-primary" id="os-start">Start station</button><span id="os-timer" class="f-tag">Ready</span><button class="f-secondary" id="os-reveal">Reveal checklist</button></div><div id="os-checks" hidden></div><p id="os-result" role="status"></p></div>\n</section>\n'
FINAL_RESEARCH = '<section id="section-research" class="workspace-section hidden final-module" aria-label="Research laboratory">\n<div class="f-hero"><div><div class="f-kicker">DISCOVERY / RESEARCH LABORATORY</div><h2>Explore the mechanics of breathing.</h2><p>Run reproducible, synthetic parameter sweeps using the same simplified passive model as Mechanics Lab.</p></div><span class="f-tag">SYNTHETIC DATA</span></div>\n<div class="f-grid"><div class="f-card"><h3>Experiment design</h3><div class="f-fields"><label>Independent variable<select id="rs-var"><option value="r">Resistance (cmH₂O/L/s)</option><option value="c">Compliance (mL/cmH₂O)</option><option value="rr">Respiratory rate (/min)</option><option value="peep">External PEEP (cmH₂O)</option></select></label><label>Minimum<input id="rs-min" type="number" value="5"></label><label>Maximum<input id="rs-max" type="number" value="40"></label><label>Data points<input id="rs-n" type="number" min="3" max="200" value="30"></label></div><p id="rs-base"></p><button class="f-secondary" id="rs-import">Import Mechanics Lab baseline</button> <button class="f-primary" id="rs-run">Run experiment</button><p id="rs-status" role="status"></p></div><div class="f-card"><h3>Descriptive statistics</h3><label class="f-label">Outcome<select id="rs-out"><option value="pip">Peak pressure (cmH₂O)</option><option value="auto">Intrinsic PEEP (cmH₂O)</option><option value="tau">Time constant (s)</option><option value="vt">Delivered VT (mL)</option><option value="mv">Minute ventilation (L/min)</option></select></label><div id="rs-stats" class="f-stats"></div><p>Correlation and standard deviation describe these deterministic model outputs only. They are not clinical evidence, inferential statistics or patient data.</p></div></div>\n<div class="f-card"><div class="f-line"><h3>Parameter-response curve</h3><div><button class="f-secondary" id="rs-csv" disabled>CSV</button> <button class="f-secondary" id="rs-json" disabled>JSON</button> <button class="f-secondary" id="rs-report" disabled>Text report</button></div></div><svg id="rs-plot" viewBox="0 0 700 320" role="img" aria-label="Synthetic parameter response graph"></svg><div id="rs-table" class="f-scroll"></div></div>\n</section>\n'
FINAL_SCRIPT = '(function(){\'use strict\';\nconst $=id=>document.getElementById(id), text=(id,v)=>$(id).textContent=v, make=(tag,t,cl)=>{const e=document.createElement(tag);if(t!=null)e.textContent=t;if(cl)e.className=cl;return e}, stat=(k,v)=>{const e=make(\'div\',null,\'f-stat\');e.append(make(\'small\',k),make(\'strong\',v));return e};\nconst saveFile=(name,body,type=\'text/plain\')=>{const u=URL.createObjectURL(new Blob([body],{type}));const a=make(\'a\');a.href=u;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),1000)};\nconst questionBank=[["Physiology", "Foundation", "What is the major determinant of PaCO₂ at a fixed rate of CO₂ production?", ["Alveolar ventilation", "Inspired oxygen fraction", "Hemoglobin concentration", "Pulmonary capillary pressure"], 0, "PaCO₂ varies inversely with alveolar ventilation at a fixed CO₂ production rate."], ["Physiology", "Foundation", "Which lung region has the highest V/Q ratio in an upright healthy person?", ["Base", "Apex", "All regions equal", "Main bronchi"], 1, "Both ventilation and perfusion decrease toward the apex, but perfusion decreases more steeply."], ["Physiology", "Foundation", "A ventilated but completely unperfused alveolus represents what?", ["True shunt", "Normal V/Q", "Alveolar dead space", "Diffusion equilibrium"], 2, "Ventilation without perfusion is alveolar dead space; V/Q approaches infinity."], ["Physiology", "Advanced", "Which mechanism usually has the least improvement with supplemental oxygen?", ["Low inspired oxygen", "Pure hypoventilation", "Low V/Q mismatch", "Large true right-to-left shunt"], 3, "Shunted blood bypasses ventilated gas-exchange units, limiting its response to supplemental oxygen."], ["Physiology", "Advanced", "VT is 500 mL, dead space is 150 mL, and RR is 12/min. What is alveolar ventilation?", ["6.0 L/min", "4.2 L/min", "1.8 L/min", "7.8 L/min"], 1, "(500 − 150) × 12 = 4200 mL/min."], ["Physiology", "Advanced", "Which change shifts the oxyhemoglobin dissociation curve to the right?", ["Lower temperature", "Lower PaCO₂", "Higher pH", "Higher 2,3-BPG"], 3, "Higher 2,3-BPG reduces hemoglobin oxygen affinity and favors unloading. Higher temperature and CO₂ also shift right."], ["ABG", "Foundation", "pH 7.25, PaCO₂ 60 mmHg, bicarbonate 26 mmol/L. Which primary process is most consistent?", ["Respiratory acidosis", "Metabolic acidosis", "Respiratory alkalosis", "Metabolic alkalosis"], 0, "Acidemia with elevated PaCO₂ suggests primary respiratory acidosis; the mild bicarbonate increase is compatible with an acute pattern."], ["ABG", "Foundation", "pH 7.52, PaCO₂ 28, bicarbonate 22. Which primary process?", ["Metabolic acidosis", "Respiratory alkalosis", "Respiratory acidosis", "Metabolic alkalosis"], 1, "Alkalemia with a reduced PaCO₂ indicates primary respiratory alkalosis."], ["ABG", "Advanced", "Bicarbonate is 12 mmol/L in metabolic acidosis. What PaCO₂ is expected by Winter’s formula?", ["12 ± 2", "18 ± 2", "26 ± 2", "40 ± 2"], 2, "Expected PaCO₂ = 1.5 × 12 + 8 ± 2 = 26 ± 2 mmHg."], ["ABG", "Advanced", "pH 7.10, bicarbonate 10, PaCO₂ 33. What does Winter’s formula suggest?", ["Appropriate compensation", "Additional respiratory alkalosis", "Isolated respiratory acidosis", "Additional respiratory acidosis"], 3, "Expected PaCO₂ is 23 ± 2. The measured 33 is higher, supporting additional respiratory acidosis."], ["ABG", "Foundation", "PaO₂ is 80 mmHg on FiO₂ 0.40. What is P/F?", ["32", "200", "80", "320"], 1, "Divide PaO₂ by FiO₂ as a fraction: 80/0.40 = 200 mmHg. This alone does not diagnose ARDS."], ["ABG", "Advanced", "A person has Na 140, Cl 104, HCO₃ 12 mmol/L. What is the anion gap without potassium?", ["12", "36", "24", "16"], 2, "140 − (104 + 12) = 24 mmol/L. Interpret against local reference and albumin."], ["Pathology", "Foundation", "What is the principal mechanical abnormality in acute asthma?", ["Increased airway resistance", "Reduced chest wall resistance", "Increased diffusion surface", "Increased elastic recoil"], 0, "Bronchoconstriction, edema and mucus increase airway resistance."], ["Pathology", "Foundation", "Emphysema destroys alveolar septa. Which change is typical?", ["Increased elastic recoil", "Lower static lung compliance", "Increased elastic recoil and DLCO", "Reduced elastic recoil"], 3, "Loss of alveolar walls and elastic tissue reduces recoil, increases compliance and can reduce DLCO."], ["Pathology", "Advanced", "In pulmonary fibrosis, which pattern is most typical?", ["Increased TLC and normal recoil", "Reduced TLC and reduced compliance", "Increased FEV₁/FVC with increased TLC", "Isolated rise in airway resistance"], 1, "Fibrotic lungs are stiff, with reduced compliance and restrictive volumes; FEV₁/FVC is often preserved or elevated."], ["Pathology", "Advanced", "Acute pulmonary embolism directly increases which physiological component?", ["True shunt in the occluded region", "Alveolar dead space", "Alveolar surface area", "Hemoglobin affinity"], 1, "Obstruction of blood flow produces ventilated but underperfused regions, increasing alveolar dead space."], ["Pathology", "Foundation", "What is the characteristic mechanism in ARDS?", ["Isolated bronchial smooth muscle contraction", "Loss of central respiratory drive only", "Inflammatory alveolar-capillary barrier injury", "Increased pulmonary surfactant production"], 2, "Increased permeability causes edema and loss of aerated lung units, with impaired oxygenation and reduced compliance."], ["Pathology", "Advanced", "Why may conventional pulse oximetry be misleading in carbon monoxide poisoning?", ["It always reports zero", "It directly measures PaCO₂", "It measures carboxyhemoglobin accurately", "It cannot reliably distinguish oxyhemoglobin from carboxyhemoglobin"], 3, "Conventional two-wavelength oximetry can be falsely reassuring; co-oximetry is used to assess carboxyhemoglobin."], ["Mechanics", "Foundation", "VT is 450 mL, Pplat 25, total PEEP 10 cmH₂O. What is static compliance?", ["15", "30", "45", "67.5"], 1, "Static compliance = VT/(Pplat − total PEEP) = 450/15 = 30 mL/cmH₂O."], ["Mechanics", "Foundation", "PIP is 35, Pplat 20, and inspiratory flow is 1 L/s. Estimate resistance under passive constant-flow assumptions.", ["15", "20", "35", "55"], 0, "Resistive pressure = PIP − Pplat = 15 cmH₂O. Divide by 1 L/s."], ["Mechanics", "Advanced", "Resistance is 20 cmH₂O/L/s and compliance is 50 mL/cmH₂O. What is the time constant?", ["0.1 s", "10 s", "1 s", "100 s"], 2, "Convert compliance to 0.05 L/cmH₂O; tau = R × C = 1 second."], ["Mechanics", "Advanced", "Which flow-time finding suggests incomplete passive exhalation before the next breath?", ["Inspiratory flow reaches zero during hold", "Expiratory flow returns to baseline early", "Pressure falls to external PEEP", "Expiratory flow remains negative at the next inspiration"], 3, "Persistent expiratory flow indicates ongoing emptying and may suggest dynamic hyperinflation; verify with appropriate measurements."], ["Mechanics", "Advanced", "At unchanged constant flow and VT, PIP rises while plateau pressure remains stable. Which explanation fits best?", ["Increased resistance", "Reduced static compliance only", "Reduced total PEEP only", "Increased hemoglobin"], 0, "An increased peak-to-plateau difference suggests increased resistive pressure under suitable passive conditions."], ["Mechanics", "Foundation", "What does an inspiratory hold allow in a passive volume-controlled breath?", ["Measurement of true shunt", "Estimation of plateau pressure at zero flow", "Direct measurement of cardiac output", "Measurement of DLCO"], 1, "Zero flow minimizes resistive pressure, allowing an estimate of plateau pressure under appropriate conditions."]], stations=[["ABG interpretation", "Fictional adult: pH 7.28, PaCO₂ 58 mmHg, HCO₃ 26 mmol/L. Explain your structured interpretation, compensation and limitations.", ["Identify acidemia", "Identify elevated PaCO₂", "Identify primary respiratory acidosis", "Discuss acute versus chronic compensation", "State need for clinical context and oxygenation data"]], ["Respiratory examination", "Fictional adult presents with breathlessness. Verbally outline a structured respiratory examination.", ["Introduce yourself, consent, hand hygiene", "Assess general appearance and respiratory effort", "Inspect chest and assess expansion", "Percuss and auscultate systematically", "Summarize findings and propose relevant investigations"]], ["Ventilator waveform reasoning", "Fictional passive volume-controlled simulation: PIP rises from 25 to 38 while Pplat remains 20. Explain what to evaluate.", ["Recognize rising peak-to-plateau gradient", "State assumption of constant flow and passive patient", "Discuss increased resistance mechanisms", "Describe waveform/measurement checks", "Avoid treating a simulator result as a patient order"]], ["Oxygenation physiology", "Fictional adult: PaO₂ 75 on FiO₂ 0.50. Discuss gas-exchange mechanisms and the limits of the ratio.", ["Convert FiO₂ to fraction", "Calculate P/F = 150 mmHg", "Discuss V/Q mismatch and shunt", "Discuss other mechanisms such as diffusion or hypoventilation", "State that P/F alone is not a diagnosis"]]];\nconst account=document.body.dataset.account||\'unknown\', storage=\'aerolung-final-exam-\'+account;let records=[];try{const v=JSON.parse(localStorage.getItem(storage)||\'[]\');if(Array.isArray(v))records=v.filter(x=>Number.isFinite(x.score)&&Number.isFinite(x.total)&&x.total>0).slice(-100)}catch(e){}\nfunction persist(){try{localStorage.setItem(storage,JSON.stringify(records.slice(-100)))}catch(e){}}\nfunction performance(){const n=records.reduce((a,b)=>a+b.total,0),s=records.reduce((a,b)=>a+b.score,0);$(\'ex-stats\').replaceChildren(stat(\'Sessions\',records.length),stat(\'Questions offered\',n),stat(\'Overall accuracy\',n?Math.round(s/n*100)+\'%\':\'—\'),stat(\'Best result\',records.length?Math.max(...records.map(x=>Math.round(x.score/x.total*100)))+\'%\':\'—\'));}\nfunction pool(){return questionBank.filter(q=>($(\'ex-topic\').value===\'all\'||q[0]===$(\'ex-topic\').value)&&($(\'ex-level\').value===\'all\'||q[1]===$(\'ex-level\').value));}function availability(){text(\'ex-available\',pool().length+\' matching original questions available.\');}[\'ex-topic\',\'ex-level\'].forEach(id=>$(id).addEventListener(\'change\',availability));\nlet session=null, timer=null, lastMissed=[];function shuffle(a){a=a.slice();for(let i=a.length-1;i>0;i--){let j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}function clock(ms){let sec=Math.max(0,Math.ceil(ms/1000));return String(Math.floor(sec/60)).padStart(2,\'0\')+\':\'+String(sec%60).padStart(2,\'0\')}\nfunction tick(){if(!session)return;if(session.deadline){text(\'ex-timer\',clock(session.deadline-Date.now()));if(Date.now()>=session.deadline)finish(true)}else text(\'ex-timer\',\'Tutor mode\');}\nfunction renderQuestion(){if(!session)return;const i=session.i,q=session.q[i],ans=session.answers[i];text(\'ex-progress\',`Question ${i+1} of ${session.q.length} · ${q[0]} · ${q[1]}`);$(\'ex-bar\').value=i+1;$(\'ex-bar\').max=session.q.length;text(\'ex-question\',q[2]);$(\'ex-options\').replaceChildren(...q[3].map((v,j)=>{const b=make(\'button\',String.fromCharCode(65+j)+\'. \'+v,\'f-option\');b.type=\'button\';b.setAttribute(\'aria-pressed\',String(ans===j));b.disabled=session.mode===\'practice\'&&ans!=null;b.onclick=()=>{if(!session)return;if(session.deadline&&Date.now()>=session.deadline){finish(true);return}session.answers[i]=j;renderQuestion()};return b}));const reveal=session.mode===\'practice\'&&ans!=null;$(\'ex-feedback\').hidden=!reveal;if(reveal)text(\'ex-feedback\',(ans===q[4]?\'Correct. \':\'Incorrect. Correct answer: \'+q[3][q[4]]+\'. \')+q[5]);$(\'ex-prev\').disabled=i===0;$(\'ex-next\').disabled=i===session.q.length-1;text(\'ex-finish\',session.answers.filter(x=>x!=null).length===session.q.length?\'Submit & review\':\'Finish session\');tick();}\nfunction start(){if(session&&!confirm(\'Discard the current session?\'))return;const list=shuffle(pool());if(!list.length){text(\'ex-available\',\'No questions match these settings.\');return;}const count=$(\'ex-count\').value===\'all\'?list.length:Math.min(list.length,Number($(\'ex-count\').value));const mode=$(\'ex-mode\').value;session={q:list.slice(0,count).map(q=>{const choices=shuffle(q[3].map((v,i)=>({v,correct:i===q[4]})));return [q[0],q[1],q[2],choices.map(x=>x.v),choices.findIndex(x=>x.correct),q[5]]}),answers:Array(count).fill(null),i:0,mode,deadline:mode===\'exam\'?Date.now()+count*90000:null};$(\'ex-review\').hidden=true;$(\'ex-session\').hidden=false;clearInterval(timer);timer=setInterval(tick,250);renderQuestion();$(\'ex-session\').scrollIntoView({block:\'start\',behavior:\'smooth\'});}\nfunction finish(auto=false){if(!session)return;if(!auto&&session.answers.some(x=>x==null)&&!confirm(\'Submit with unanswered questions?\'))return;clearInterval(timer);const s=session;session=null;let correct=0;lastMissed=[];$(\'ex-review-list\').replaceChildren();s.q.forEach((q,i)=>{const a=s.answers[i],ok=a===q[4];if(ok)correct++;else lastMissed.push(q[0]+\': \'+q[2]);const box=make(\'div\',null,\'f-review-item\');box.append(make(\'b\',(i+1)+\'. \'+q[2]),make(\'p\',ok?\'Correct\':\'Your answer: \'+(a==null?\'Unanswered\':q[3][a]),ok?\'f-good\':\'f-bad\'),make(\'p\',\'Correct answer: \'+q[3][q[4]]),make(\'p\',q[5]));$(\'ex-review-list\').append(box)});records.push({date:new Date().toISOString(),mode:s.mode,score:correct,total:s.q.length,topics:[...new Set(s.q.map(q=>q[0]))]});persist();performance();text(\'ex-summary\',(auto?\'Time expired · \':\'\')+`${correct} / ${s.q.length} correct (${Math.round(100*correct/s.q.length)}%). Unanswered questions count as incorrect.`);$(\'ex-session\').hidden=true;$(\'ex-review\').hidden=false;$(\'ex-review\').scrollIntoView({block:\'start\',behavior:\'smooth\'});}\n$(\'ex-start\').onclick=start;$(\'ex-prev\').onclick=()=>{if(session&&session.i>0){session.i--;renderQuestion()}};$(\'ex-next\').onclick=()=>{if(session&&session.i<session.q.length-1){session.i++;renderQuestion()}};$(\'ex-finish\').onclick=()=>finish();$(\'ex-export\').onclick=()=>saveFile(\'aerolung-exam-results.json\',JSON.stringify(records,null,2),\'application/json\');$(\'ex-clear\').onclick=()=>{if(confirm(\'Clear this browser’s saved exam results?\')){records=[];persist();performance()}};$(\'ex-tutor\').onclick=()=>{if(!lastMissed.length){lyraUltimateOpen();lyraUltimateQuick(\'Help me revise respiratory physiology\');return}lyraUltimateOpen();lyraUltimateQuick(\'Explain \'+lastMissed[0].slice(0,450))};availability();performance();\nlet osDeadline=0,osInterval;stations.forEach((s,i)=>{const o=make(\'option\',s[0]);o.value=i;$(\'os-select\').append(o)});function osStation(){return stations[Number($(\'os-select\').value)]}function osReset(){clearInterval(osInterval);osDeadline=0;text(\'os-brief\',osStation()[1]);text(\'os-timer\',\'Ready\');text(\'os-result\',\'\');$(\'os-checks\').hidden=true;$(\'os-checks\').replaceChildren()}$(\'os-select\').onchange=osReset;osReset();$(\'os-start\').onclick=()=>{osReset();osDeadline=Date.now()+Number($(\'os-min\').value)*60000;const step=()=>{const left=osDeadline-Date.now();text(\'os-timer\',left>0?clock(left):\'Time ended\');if(left<=0)clearInterval(osInterval)};step();osInterval=setInterval(step,250)};$(\'os-reveal\').onclick=()=>{if(!$(\'os-checks\').hidden)return;$(\'os-checks\').hidden=false;const s=osStation();s[2].forEach(v=>{const l=make(\'label\',null,\'f-check\'),c=make(\'input\');c.type=\'checkbox\';l.append(c,make(\'span\',v));c.onchange=()=>text(\'os-result\',`${$(\'os-checks\').querySelectorAll(\'input:checked\').length} / ${s[2].length} self-assessed checklist items`);$(\'os-checks\').append(l)});text(\'os-result\',\'0 / \'+s[2].length+\' self-assessed checklist items\')};\nconst defaults={mode:\'vc\',vt:500,pc:15,rr:14,c:55,r:6,peep:5,ie:2,hold:15},variables={r:[\'Resistance\',\'cmH₂O/L/s\',2,60,5,40],c:[\'Compliance\',\'mL/cmH₂O\',10,120,20,100],rr:[\'Respiratory rate\',\'/min\',5,40,8,35],peep:[\'External PEEP\',\'cmH₂O\',0,20,0,15]},outcomes={pip:[\'Peak pressure\',\'cmH₂O\'],auto:[\'Intrinsic PEEP\',\'cmH₂O\'],tau:[\'Time constant\',\'s\'],vt:[\'Delivered VT\',\'mL\'],mv:[\'Minute ventilation\',\'L/min\']};let base={...defaults},rows=[],meta=null;\nfunction baseInfo(){text(\'rs-base\',`Baseline: ${base.mode.toUpperCase()} · VT ${base.vt} mL · pressure above PEEP ${base.pc} · RR ${base.rr} · C ${base.c} · R ${base.r} · PEEP ${base.peep} · I:E 1:${base.ie} · hold ${base.hold}%`)}baseInfo();$(\'rs-import\').onclick=()=>{try{const p=aeroMechanicsParams();base={...defaults,...p};baseInfo();text(\'rs-status\',\'Imported baseline. Run a new experiment to apply it.\')}catch(e){text(\'rs-status\',\'Mechanics Lab baseline unavailable.\')}};\n$(\'rs-var\').onchange=()=>{const v=variables[$(\'rs-var\').value];$(\'rs-min\').value=v[4];$(\'rs-max\').value=v[5];$(\'rs-min\').min=$(\'rs-max\').min=v[2];$(\'rs-min\').max=$(\'rs-max\').max=v[3]};$(\'rs-var\').onchange();\nconst mean=a=>a.reduce((s,v)=>s+v,0)/a.length, fmt=n=>Number.isFinite(n)?Number(n.toPrecision(5)).toString():\'—\';const sd=a=>Math.sqrt(a.reduce((s,v)=>s+(v-mean(a))**2,0)/(a.length-1));function corr(x,y){const mx=mean(x),my=mean(y),dx=sd(x),dy=sd(y);return dx&&dy?x.reduce((s,v,i)=>s+(v-mx)*(y[i]-my),0)/((x.length-1)*dx*dy):NaN}\nfunction svgEl(t,a,v){const e=document.createElementNS(\'http://www.w3.org/2000/svg\',t);Object.entries(a).forEach(([k,x])=>e.setAttribute(k,x));if(v!=null)e.textContent=v;return e}\nfunction draw(){if(!rows.length)return;const out=$(\'rs-out\').value,x=rows.map(r=>r.x),y=rows.map(r=>r[out]);$(\'rs-stats\').replaceChildren(stat(\'Mean\',fmt(mean(y))),stat(\'Sample SD\',fmt(sd(y))),stat(\'Range\',fmt(Math.min(...y))+\' – \'+fmt(Math.max(...y))),stat(\'Pearson r\',fmt(corr(x,y))));const svg=$(\'rs-plot\');svg.replaceChildren();const l=68,r=675,t=25,b=262,x0=x[0],x1=x.at(-1);let y0=Math.min(...y),y1=Math.max(...y);if(y1===y0){y0-=1;y1+=1}const X=v=>l+(v-x0)/(x1-x0)*(r-l),Y=v=>b-(v-y0)/(y1-y0)*(b-t);for(let i=0;i<=5;i++){let yy=t+i*(b-t)/5,xx=l+i*(r-l)/5;svg.append(svgEl(\'line\',{x1:l,x2:r,y1:yy,y2:yy,stroke:\'#344354\',\'stroke-width\':.7}),svgEl(\'text\',{x:l-8,y:yy+4,fill:\'#aabccd\',\'font-size\':11,\'text-anchor\':\'end\'},fmt(y1-i*(y1-y0)/5)),svgEl(\'text\',{x:xx,y:b+17,fill:\'#aabccd\',\'font-size\':11,\'text-anchor\':\'middle\'},fmt(x0+i*(x1-x0)/5)))}svg.append(svgEl(\'polyline\',{points:rows.map(q=>X(q.x)+\',\'+Y(q[out])).join(\' \'),stroke:\'#5be0c6\',\'stroke-width\':2.5,fill:\'none\'}),svgEl(\'text\',{x:15,y:15,fill:\'#aabccd\',\'font-size\':11},outcomes[out].join(\' · \')),svgEl(\'text\',{x:(l+r)/2,y:305,fill:\'#aabccd\',\'font-size\':12,\'text-anchor\':\'middle\'},variables[meta.variable].slice(0,2).join(\' · \')));const table=make(\'table\'),head=make(\'thead\'),tr=make(\'tr\');[variables[meta.variable][0],...Object.values(outcomes).map(v=>v[0])].forEach(v=>tr.append(make(\'th\',v)));head.append(tr);table.append(head);const body=make(\'tbody\');rows.forEach(row=>{const tr=make(\'tr\');[\'x\',...Object.keys(outcomes)].forEach(k=>tr.append(make(\'td\',fmt(row[k]))));body.append(tr)});table.append(body);$(\'rs-table\').replaceChildren(table);}\n$(\'rs-run\').onclick=()=>{const variable=$(\'rs-var\').value,v=variables[variable],lo=Number($(\'rs-min\').value),hi=Number($(\'rs-max\').value),n=Number($(\'rs-n\').value);if(!$(\'rs-min\').value||!$(\'rs-max\').value||!Number.isFinite(lo)||!Number.isFinite(hi)||lo<v[2]||hi>v[3]||lo>=hi||!Number.isInteger(n)||n<3||n>200){text(\'rs-status\',`Use ${v[2]}–${v[3]}, minimum below maximum, and 3–200 points.`);return}try{const result=Array.from({length:n},(_,i)=>{const x=lo+(hi-lo)*i/(n-1),m=aeroComputeMechanics({...base,[variable]:x});const q={x,pip:m.pip,auto:m.auto,tau:m.tau,vt:m.vt,mv:m.mv};if(Object.values(q).some(a=>!Number.isFinite(a)))throw Error(\'Nonfinite output\');return q});rows=result;meta={variable,units:v[1],min:lo,max:hi,n,baseline:{...base},model:\'Passive single-compartment periodic steady state; synthetic only\'};draw();[\'rs-csv\',\'rs-json\',\'rs-report\'].forEach(id=>$(id).disabled=false);text(\'rs-status\',n+\' synthetic points generated.\')}catch(e){text(\'rs-status\',\'Could not run the model. Check baseline settings.\')}};$(\'rs-out\').onchange=draw;$(\'rs-csv\').onclick=()=>{if(rows.length)saveFile(\'aerolung-synthetic-sweep.csv\',[meta.variable+\'_\'+meta.units+\',peak_pressure_cmH2O,intrinsic_peep_cmH2O,tau_s,delivered_vt_ml,minute_vent_l_min\',...rows.map(r=>[\'x\',\'pip\',\'auto\',\'tau\',\'vt\',\'mv\'].map(k=>r[k]).join(\',\'))].join(\'\\n\'),\'text/csv\')};$(\'rs-json\').onclick=()=>{if(rows.length)saveFile(\'aerolung-synthetic-sweep.json\',JSON.stringify({meta,rows},null,2),\'application/json\')};$(\'rs-report\').onclick=()=>{if(rows.length){const out=$(\'rs-out\').value,y=rows.map(r=>r[out]);saveFile(\'aerolung-research-summary.txt\',\'AEROLUNG | SYNTHETIC MODEL REPORT\\nNot patient data or clinical evidence.\\n\'+JSON.stringify(meta,null,2)+\'\\nOutcome: \'+outcomes[out].join(\' / \')+\'\\nMean: \'+fmt(mean(y))+\'\\nSample SD: \'+fmt(sd(y))+\'\\nPearson r: \'+fmt(corr(rows.map(r=>r.x),y))+\'\\nNo inferential or clinical conclusion is supported.\') }};\nwindow.aeroNav=function(tab){switchWorkspaceTab(tab);$(\'final-sidebar\').classList.remove(\'f-open\');$(\'f-menu\').setAttribute(\'aria-expanded\',\'false\');window.scrollTo({top:0,behavior:\'instant\'})};window.aeroModule=function(name){$(\'final-sidebar\').classList.remove(\'f-open\');$(\'f-menu\').setAttribute(\'aria-expanded\',\'false\');if(name===\'mechanics\')aeroOpenMechanics();if(name===\'disease\')aeroOpenAnatomy();if(name===\'icu\')aeroOpenICU();if(name===\'lyra\')lyraUltimateOpen();if(name===\'tools\')openAdvancedTools();};$(\'f-menu\').onclick=()=>{$(\'final-sidebar\').classList.toggle(\'f-open\');$(\'f-menu\').setAttribute(\'aria-expanded\',String($(\'final-sidebar\').classList.contains(\'f-open\')))};document.addEventListener(\'click\',e=>{if($(\'final-sidebar\').classList.contains(\'f-open\')&&!$(\'final-sidebar\').contains(e.target)&&!$(\'f-menu\').contains(e.target)){$(\'final-sidebar\').classList.remove(\'f-open\');$(\'f-menu\').setAttribute(\'aria-expanded\',\'false\')}});\nconst oldSwitch=window.switchWorkspaceTab;window.switchWorkspaceTab=function(tab){if(!$(\'section-\'+tab)||!$(\'tab-\'+tab))return;oldSwitch(tab);document.querySelector(\'.f-intro\').hidden=tab!==\'dashboard\';text(\'f-current\',({dashboard:\'Simulation workspace\',analytics:\'Telemetry & ABG\',protocols:\'Clinical protocols\',history:\'Simulation history\',academy:\'Examination academy\',research:\'Research lab\'})[tab]||tab);document.querySelectorAll(\'.f-nav[aria-current]\').forEach(e=>e.removeAttribute(\'aria-current\'));$(\'tab-\'+tab).setAttribute(\'aria-current\',\'page\');if(tab===\'history\'&&typeof refreshNexus===\'function\')refreshNexus();if(tab===\'analytics\')window.dispatchEvent(new Event(\'resize\'))};\n})();\n'
FINAL_LOGIN = '<body class="f-login-page"><div class="f-login"><section class="f-login-left"><div class="f-brand"><span class="f-mark"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17h6l5-11 5 20 4-9h6"/></svg></span><div><strong>AeroLung</strong><small>RESPIRATORY STUDIO</small></div></div><div class="f-kicker">CLINICAL LEARNING / SIMULATION</div><h1>Understand respiratory medicine in motion.</h1><p>One environment for respiratory physiology, virtual clinical cases, examinations and exploratory research.</p><p>Educational simulations only. Never enter identifiable patient information.</p></section><section class="f-login-right"><form action="/login" method="POST" class="f-login-form"><div class="f-kicker">YOUR WORKSPACE</div><h2>Welcome back.</h2><p>Sign in to AeroLung.</p>{% for message in get_flashed_messages() %}<div class="f-warning" role="alert">{{ message }}</div>{% endfor %}<label for="final-user">Username</label><input id="final-user" class="glass-input" name="username" autocomplete="username" required><label for="final-pass">Password</label><input id="final-pass" class="glass-input" type="password" name="password" autocomplete="current-password" required><button type="submit" class="f-primary">Sign in</button><p>For medical education and simulation only.</p></form></section></div></body>'

# All pre-existing dashboard components, IDs, APIs and simulation engine remain in place.
import re as _final_re
DASHBOARD_HTML = _final_re.sub(r'<!-- TOP NAVIGATION BAR -->.*?</header>', FINAL_HEADER, DASHBOARD_HTML, count=1, flags=_final_re.S)
DASHBOARD_HTML = _final_re.sub(r'    <div class="px-6 pt-[23]"><button type="button" onclick="aeroOpen(?:Mechanics|Anatomy|ICU)\(\)".*?</div>\n', '', DASHBOARD_HTML, flags=_final_re.S)
DASHBOARD_HTML = DASHBOARD_HTML.replace('<body class="min-h-screen flex flex-col">', '<body class="min-h-screen flex flex-col" data-account="{{ session.get(\'user_id\', \'\') }}">', 1)
DASHBOARD_HTML = DASHBOARD_HTML.replace('<main class="flex-1 p-6 md:p-8 max-w-[1600px] w-full mx-auto space-y-6">', '<main class="f-content space-y-6">'+FINAL_INTRO, 1)
# The previous NEXUS insertion marker no longer matched the actual dashboard. Restore it explicitly.
if 'id="advanced-command-center"' not in DASHBOARD_HTML:
    DASHBOARD_HTML = DASHBOARD_HTML.replace('    </main>', '    <div id="section-history" class="workspace-section hidden">'+ADVANCED_COMMAND_CENTER+'</div>\n    </main>', 1)
else:
    DASHBOARD_HTML = DASHBOARD_HTML.replace('<section id="advanced-command-center"', '<section id="section-history" class="workspace-section hidden"><section id="advanced-command-center"', 1).replace('</section>\n<script>\nlet nexusHistory=', '</section></section>\n<script>\nlet nexusHistory=',1)
DASHBOARD_HTML = DASHBOARD_HTML.replace('    </main>', '{% raw %}'+FINAL_ACADEMY+FINAL_RESEARCH+'{% endraw %}\n    </main></div></div>', 1)
DASHBOARD_HTML = DASHBOARD_HTML.replace('</body>', '{% raw %}'+FINAL_SKIN+'<script>'+FINAL_SCRIPT+'</script>{% endraw %}\n</body>', 1)
LOGIN_HTML = GLOBAL_CSS_JS + '{% raw %}'+FINAL_SKIN+'{% endraw %}'+FINAL_LOGIN
SETTINGS_HTML = SETTINGS_HTML.replace('</body>', '{% raw %}'+FINAL_SKIN+'{% endraw %}</body>')


# AEGIS Medical Intelligence: standalone AI-first home and existing clinical modules.
def _aegis_local_reply(message, safe_context):
    """Curated educational answers; not a general language model."""
    import re
    q = re.sub(r'[^a-z0-9/ +\-]+', ' ', message.lower())
    topics = [
        (("heart failure", "hfref", "hfpef"), "HEART FAILURE\nHeart failure is a clinical syndrome in which structural or functional cardiac abnormalities impair filling or ejection. HFrEF involves reduced ejection fraction; HFpEF involves impaired filling with preserved ejection fraction. Elevated left-sided filling pressures can produce pulmonary congestion, while right-sided congestion can cause peripheral edema. Typical teaching findings include dyspnea, orthopnea and raised JVP. Echocardiography and natriuretic peptides can help support the diagnosis in context."),
        (("myocardial infarction", "stemi", "acute coronary syndrome", "heart attack"), "ACUTE CORONARY SYNDROME\nMyocardial infarction involves acute myocardial injury (a rise or fall in cardiac troponin with at least one value above the 99th percentile) with evidence of ischemia. STEMI typically reflects acute coronary occlusion with characteristic ECG changes. NSTEMI may lack persistent ST elevation. Chest pain and suspected acute coronary syndrome in real life need urgent emergency assessment."),
        (("diabetic ketoacidosis", "dka"), "DIABETIC KETOACIDOSIS\nInsulin deficiency and increased counterregulatory hormones stimulate lipolysis and ketogenesis. The result is ketosis, metabolic acidosis and usually hyperglycemia. Osmotic diuresis causes dehydration; deep Kussmaul respirations compensate for the acidosis. Serum potassium may initially be normal or high despite total-body depletion. Real DKA is an emergency."),
        (("stroke", "aphasia"), "STROKE\nSudden focal neurological deficits suggest stroke. Ischemic stroke reflects interrupted cerebral blood flow; hemorrhagic stroke involves bleeding. Clinical localization is followed by urgent brain imaging, with noncontrast CT useful to detect hemorrhage. Early CT may be normal in ischemia. Suspected real stroke needs immediate emergency assessment."),
        (("iron deficiency", "microcytic anemia", "microcytic anaemia"), "IRON DEFICIENCY ANEMIA\nReduced iron availability limits hemoglobin synthesis and often leads to microcytic, hypochromic red cells. Low ferritin supports depleted iron stores, although inflammation can raise ferritin. Transferrin saturation is often low and total iron-binding capacity increased. The underlying cause of iron loss or impaired absorption matters."),
        (("pulmonary embolism",), "PULMONARY EMBOLISM\nEmbolic obstruction of pulmonary arteries can increase alveolar dead space and right ventricular afterload. Clinical probability guides investigation. D-dimer may help exclude PE in appropriately selected lower-risk patients; imaging is often required to establish the diagnosis. Suspected real PE requires prompt medical assessment."),
        (("glomerulonephritis", "nephritic syndrome"), "NEPHRITIC SYNDROME\nGlomerular inflammation can produce hematuria, red cell casts, hypertension, reduced GFR and variable proteinuria. A nephrotic syndrome instead emphasizes heavy proteinuria, hypoalbuminemia and edema. Complement levels, history and other investigations help distinguish causes."),
        (("sensitivity", "specificity", "predictive value"), "DIAGNOSTIC TEST PERFORMANCE\nSensitivity = TP/(TP+FN): the proportion of diseased individuals correctly identified. Specificity = TN/(TN+FP): the proportion without disease correctly identified. Positive and negative predictive values depend on prevalence. A positive likelihood ratio equals sensitivity/(1-specificity); a negative likelihood ratio equals (1-sensitivity)/specificity."),
        (("p value", "p-value", "confidence interval", "statistical significance"), "STATISTICAL INTERPRETATION\nA p-value describes how incompatible observed or more extreme data are with a specified null model, under its assumptions. It is not the probability that the null hypothesis is true. A confidence interval expresses estimation uncertainty; interpret its width, effect size, and clinical relevance, not just whether it excludes the null."),
        (("pico", "research question", "study design"), "RESEARCH DESIGN\nPICO frames a question using Population, Intervention, Comparator and Outcome. Choose a design that fits the question: randomized trials for intervention effects, cohort studies for incidence and longitudinal associations, cross-sectional studies for prevalence and contemporaneous associations, and case-control studies for associations with uncommon outcomes. Consider bias, confounding and feasibility."),
        (("acute kidney injury", "aki"), "ACUTE KIDNEY INJURY\nA rapid decline in kidney function may be classified by mechanisms: prerenal (reduced perfusion), intrinsic renal (parenchymal injury), or postrenal (obstruction). Changes in creatinine and urine output help detect AKI. History, volume assessment, urinalysis and investigation for obstruction help identify the cause."),
    ]
    for keys, answer in topics:
        if any(re.search(r'\b'+re.escape(k)+r'\b', q) for k in keys):
            return answer
    if any(x in q for x in ('help', 'what can you do', 'commands', 'capabilities')):
        return 'LYRA LOCAL TUTOR\nAsk about heart failure, MI, DKA, stroke, iron deficiency anemia, glomerulonephritis, AKI, pulmonary embolism, ABGs, respiratory mechanics, sensitivity and specificity, PICO or confidence intervals. You can also say “Open virtual hospital”, “Open mechanics lab”, “Open academy” or “Open research studio”. Local answers are curated, not generated. Select AI mode for broader questions if API billing is available.'
    if any(re.search(r'\b'+re.escape(t)+r'\b', q) for t in ('abg','respiratory','asthma','copd','ards','peep','compliance','resistance','ventilation','oxygenation','paco2','pao2','dead space','shunt','tidal volume','p/f ratio','plateau pressure','mechanics lab','research lab','examination academy','osce','current values')):
        return _lyra_local_reply(message, safe_context)
    return 'I do not have a curated local answer for that question yet. Try a specific topic such as heart failure, STEMI, DKA, stroke, iron deficiency anemia, AKI, ABG interpretation, PICO or sensitivity and specificity. Optional AI mode can answer broader questions when API access is available. I will not invent an answer in local mode.'


AEGIS_HTML = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>AEGIS | Medical Intelligence</title><style>\n:root{color-scheme:dark;--bg:#0a0c13;--surface:#111520;--line:#252b38;--text:#f1f3f8;--muted:#a2adbf;--accent:#a8bbff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 -apple-system,BlinkMacSystemFont,\'Segoe UI\',sans-serif}button,input,textarea,select{font:inherit}button,a{ -webkit-tap-highlight-color:transparent}button{cursor:pointer}button:disabled{opacity:.5;cursor:not-allowed}button:focus-visible,a:focus-visible,textarea:focus-visible,select:focus-visible{outline:2px solid #b0c2ff;outline-offset:4px}a{color:inherit;text-decoration:none}[hidden]{display:none!important}.shell{max-width:1440px;margin:auto;min-height:100vh}.bar{display:flex;align-items:center;gap:24px;justify-content:space-between;padding:22px clamp(18px,5vw,72px);border-bottom:1px solid var(--line);position:sticky;top:0;background:#0a0c13ed;backdrop-filter:blur(18px);z-index:10}.brand{display:flex;align-items:center;gap:11px;font-size:19px;font-weight:650;letter-spacing:.22em}.mark{display:grid;place-items:center;width:33px;height:33px;border:1px solid #7b91e2;border-radius:11px;background:#1b2543;color:#c9d6ff}.mark svg{width:22px;height:22px}.bar nav{display:flex;gap:6px;align-items:center}.nav{color:var(--muted);background:transparent;border:0;border-radius:8px;padding:9px 13px;font-size:13px;white-space:nowrap}.nav:hover,.nav[aria-current=page]{background:#1b2030;color:#e7edff}.account{display:flex;gap:14px;align-items:center;font-size:12px;color:var(--muted)}.account a:hover{color:white}.main{max-width:1020px;margin:auto;padding:56px 25px 45px}.hero{text-align:center;margin:0 auto 28px}.orb{width:155px;height:155px;position:relative;margin:0 auto 18px;display:grid;place-items:center;isolation:isolate}.orb:before{content:\'\';position:absolute;inset:6px;background:radial-gradient(circle,#889cff55,transparent 65%);filter:blur(15px);z-index:-1}.orb svg{width:100%;height:100%;filter:drop-shadow(0 0 12px #7a93ff55);animation:float 6s ease-in-out infinite}.orb.busy svg{animation:float 1.4s ease-in-out infinite}@keyframes float{50%{transform:translateY(-6px) rotate(5deg)}}.kicker{color:var(--accent);font-weight:650;font-size:10px;letter-spacing:.22em;text-transform:uppercase}.hero h1{font-size:clamp(35px,5vw,56px);font-weight:550;line-height:1.1;letter-spacing:-.055em;margin:12px 0}.hero p{color:var(--muted);margin:12px 0 0;font-size:15px}.chat{max-width:780px;margin:auto}.composer{border:1px solid #424d70;background:linear-gradient(150deg,#181d2b,#111521);border-radius:19px;padding:14px;box-shadow:0 12px 48px #0003}.composer textarea{width:100%;resize:vertical;background:transparent;border:0;outline:none;color:white;min-height:64px;max-height:200px;padding:8px 9px;font-size:16px}.composer textarea::placeholder{color:#8c96aa}.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.between{justify-content:space-between}.muted{color:var(--muted);font-size:12px}.button{border:1px solid #3b455d;background:#20283b;color:#eef2ff;padding:9px 14px;border-radius:9px;font-weight:600;font-size:13px;display:inline-flex;align-items:center;gap:8px}.button:hover{background:#2c3650}.primary{color:#0b1022;background:#b4c4ff;border-color:#b4c4ff}.primary:hover{background:#d4dfff}.plain{border:0;background:transparent;color:var(--muted)}.plain:hover{background:#252b3c}.mode{font-size:11px;padding:6px 8px;border-radius:7px;background:#101520;color:#d1dbef;border:1px solid #343e54}.status{margin:10px 5px 0;min-height:20px;color:var(--muted);font-size:11px}.chips{display:flex;justify-content:center;gap:7px;flex-wrap:wrap;margin:13px 0 0}.chip{border:1px solid var(--line);border-radius:99px;background:transparent;color:#b5bfd3;padding:7px 12px;font-size:12px}.chip:hover{border-color:#8296e5;color:white}.section-title{font-size:12px;text-transform:uppercase;letter-spacing:.12em;color:#b5bfd3;font-weight:650;margin:40px 0 13px}.tiles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.tile{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:20px 17px;min-height:166px;text-align:left;color:var(--text);display:flex;flex-direction:column;align-items:flex-start;gap:9px;transition:background .15s,border-color .15s}.tile:hover{background:#191f2d;border-color:#6273a7}.tile svg{width:24px;height:24px;stroke:#a9bcff;fill:none;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}.tile strong{font-size:15px;font-weight:650;margin-top:5px}.tile small{font-size:12px;color:var(--muted);line-height:1.55}.tile .go{margin-top:auto;color:#a9bcff;font-size:12px}.foot{border-top:1px solid var(--line);margin:34px 0 0;padding:15px 0 0;display:flex;gap:12px;justify-content:space-between;font-size:11px;color:#a2adbf}.conversation{display:grid;gap:12px;margin-bottom:16px;max-height:54vh;overflow:auto;padding:5px 4px}.msg{padding:12px 15px;border-radius:13px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px}.msg.user{background:#252e47;justify-self:end;max-width:90%}.msg.assistant{background:#111520;border:1px solid var(--line)}.msg .speaker{font-size:10px;color:var(--accent);letter-spacing:.09em;font-weight:700;margin-bottom:6px}.viewhead{margin:0 0 24px}.viewhead h1{font-size:36px;letter-spacing:-.045em;line-height:1.15;font-weight:550;margin:8px 0}.viewhead p{color:var(--muted);max-width:650px}.panel{background:var(--surface);border:1px solid var(--line);border-radius:15px;padding:22px}.cases{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.casecard{display:grid;gap:10px;color:var(--text);background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:20px;text-align:left}.casecard:hover{border-color:#8193d6}.casecard strong{font-size:19px}.casecard span{color:var(--muted);font-size:13px}.casecard .spec{color:var(--accent);font-size:10px;letter-spacing:.1em;text-transform:uppercase}.casegrid{display:grid;grid-template-columns:1fr 1.25fr;gap:16px;align-items:start}.casegrid h2,.panel h2{font-size:18px;margin:0 0 12px;font-weight:650}.vitals{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:12px 0}.vital{background:#0b0f19;border:1px solid #2a3348;border-radius:9px;padding:10px}.vital small{display:block;color:var(--muted);font-size:11px}.vital strong{font-size:21px;color:#d7e1ff;font-weight:600}.clue{padding:13px 0;border-bottom:1px solid var(--line)}.clue strong{display:block;color:#c6d4ff;margin-bottom:4px}.clue p{margin:0;font-size:14px}.options{display:grid;gap:8px;margin:15px 0}.option{background:#151a29;border:1px solid #343e54;color:#f1f3f8;text-align:left;padding:11px 12px;border-radius:8px}.option:hover,.option[aria-pressed=true]{background:#293453;border-color:#93a7ff}.feedback{background:#18253b;padding:14px;border-radius:9px;margin-top:12px;white-space:pre-wrap}.workspace-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.workspace-grid .tile{min-height:148px}.empty{color:var(--muted);padding:12px 0}.history{font-size:13px;margin:10px 0;color:#a9b8cc}.login{max-width:430px;margin:0 auto;padding:9vh 24px}.login h1{font-size:36px;letter-spacing:-.04em;line-height:1.2;font-weight:550}.login label{display:block;margin:13px 0;color:var(--muted);font-size:13px}.login input{display:block;width:100%;background:#0b0e18;color:white;border:1px solid #343e54;border-radius:9px;padding:12px;margin-top:6px}.login .primary{width:100%;justify-content:center;margin-top:8px}.error{color:#ffc2bd;font-size:13px}@media(max-width:760px){.bar{padding:14px 16px;flex-wrap:wrap;gap:8px}.bar nav{order:3;width:100%;overflow:auto}.nav{font-size:12px;padding:8px 10px}.account{margin-left:auto}.main{padding:32px 16px}.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}.tile{min-height:148px;padding:15px}.casegrid,.cases{grid-template-columns:1fr}.hero h1{font-size:37px}.orb{width:123px;height:123px}.foot{flex-direction:column}.workspace-grid{grid-template-columns:1fr}}@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}\n</style>{% raw %}<style>\n:root{color-scheme:light;--bg:#f5f3ed;--surface:#fffdf8;--line:#dedfd4;--text:#172b29;--muted:#596c66;--accent:#215d4b}body{background:var(--bg);font-family:system-ui,-apple-system,BlinkMacSystemFont,\'Segoe UI\',sans-serif}.shell{max-width:none}.bar{max-width:none;padding:16px clamp(20px,5vw,80px);background:#f5f3edee;border-bottom:1px solid #d7dcd1;gap:20px}.brand{font-weight:760;letter-spacing:.14em;font-size:18px}.mark{background:#173f35;border:0;color:#f0f6dd;border-radius:8px}.nav{color:#52655d}.nav:hover,.nav[aria-current=page]{background:#e0e8d9;color:#214b3c}.account a:hover{color:#173f35}.main{max-width:1320px;padding:32px clamp(18px,4vw,48px) 40px}.hero{text-align:left;margin:0;position:relative;overflow:hidden;display:grid;grid-template-columns:1.5fr 1fr;align-items:center;min-height:244px;background:#183e35;color:#f7f5e9;padding:34px 42px;border-radius:4px 36px 4px 4px}.hero-copy{position:relative;z-index:1}.hero h1{font-family:Georgia,\'Times New Roman\',serif;font-size:clamp(40px,5.4vw,72px);font-weight:400;letter-spacing:-.055em;line-height:1.04;margin:14px 0}.hero p{color:#d5e2d3;max-width:440px;font-size:15px}.hero .kicker{color:#c7dfa5;letter-spacing:.15em}.hero-index{font:11px system-ui;letter-spacing:.17em;color:#b5cbbb;margin-top:28px}.hero-art{width:100%;max-height:245px;opacity:.94;align-self:center;justify-self:center}.orb{display:none}.studio{display:grid;grid-template-columns:minmax(0,1.65fr) minmax(0,1fr);gap:24px;margin-top:28px;align-items:start}.chat{max-width:none;margin:0;min-width:0}.section-title{margin:0 0 12px;color:#406052;letter-spacing:.15em;font-size:11px}.studio-title{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin-bottom:12px}.studio-title h2{font:normal 28px Georgia,serif;letter-spacing:-.04em;margin:0}.studio-title span{font-size:11px;color:#60746a}.composer{background:#fffef9;border:1px solid #b7c8b9;border-radius:12px;box-shadow:0 5px 0 #e4e8df;padding:13px}.composer textarea{color:#172b29;min-height:90px}.composer textarea::placeholder{color:#79867c}.mode{background:#eef1e8;color:#29483b;border-color:#d2dccb;font-size:12px}.button{background:#e7ede2;color:#21483a;border-color:#c9d6c6;border-radius:7px}.button:hover{background:#dbe7d5}.button.primary{color:#fffdf8;background:#215d4b;border-color:#215d4b}.button.primary:hover{background:#2c715b}.button.plain{color:#52675d;background:transparent;border-color:transparent}.button.plain:hover{background:#e5ebe0}.status{font-size:12px;color:#52675d}.chips{justify-content:flex-start}.chip{border-color:#ced9c9;color:#3c5e4f;background:#f8faf3}.chip:hover{border-color:#306751;color:#21483a}.conversation{max-height:58vh;gap:14px;margin:0 0 16px;padding:0}.msg{font-size:15px;line-height:1.7;border-radius:9px}.msg.user{background:#dce8d6;color:#1b3e31}.msg.assistant{background:#fffdf8;border:1px solid #dce1d6;border-left:3px solid #357256}.msg .speaker{color:#32624e}.msg h3{font:normal 24px Georgia,serif;line-height:1.25;margin:9px 0}.msg p{margin:7px 0}.msg ul{padding-left:19px;margin:5px 0}.msg pre{white-space:pre-wrap;background:#edf0e8;padding:10px;border-radius:5px}.msg-actions{margin-top:10px;display:flex;gap:8px}.msg-actions button{font-size:11px;color:#426456;background:none;border:1px solid #d5dfcf;border-radius:5px;padding:5px 9px}.workflow{display:grid;gap:10px}.feature-case{display:grid;gap:8px;padding:20px;background:#e2e8d9;border:1px solid #c7d4be;border-radius:4px 22px 4px 4px;text-align:left;color:#183e35;cursor:pointer;width:100%}.feature-case small{font-size:10px;letter-spacing:.16em;color:#45684d;font-weight:700}.feature-case strong{font:normal 27px Georgia,serif;letter-spacing:-.035em}.feature-case p{margin:0;font-size:13px;color:#405b4c}.case-strip{display:flex;gap:16px;border-top:1px solid #c5d2bd;padding-top:11px;margin-top:7px;flex-wrap:wrap;font-size:12px}.case-strip b{font-size:17px;display:block;color:#214a38}.tiles{grid-template-columns:repeat(3,minmax(0,1fr));gap:13px}.tile{background:#fffdf8;border:1px solid #d8dfd0;min-height:145px;border-radius:8px;color:#20382e;padding:18px}.tile:hover{background:#edf2e6;border-color:#9ab598}.tile svg{stroke:#306751}.tile strong{font-weight:650}.tile .go{color:#376b54}.tools-heading{margin:36px 0 13px;display:flex;justify-content:space-between;align-items:baseline}.tools-heading h2{margin:0;font:normal 28px Georgia,serif;letter-spacing:-.04em}.tools-heading span{font-size:12px;color:var(--muted)}.viewhead{border-bottom:1px solid #d6dfd1;padding-bottom:20px}.viewhead h1{font:normal clamp(38px,5vw,60px) Georgia,serif;letter-spacing:-.045em}.panel,.casecard{background:#fffdf8;border:1px solid #d6dfd1;border-radius:9px;color:#173f35}.casecard:hover{border-color:#739a7e;background:#eef3e8}.casecard strong{font:normal 24px Georgia,serif}.casecard .spec,.casecard .go{color:#38634c}.vital{background:#edf1e8;border:1px solid #d7e0d0}.vital strong{color:#204b39}.clue strong{color:#2d6049}.option{background:#f4f6ef;color:#253b31;border-color:#d0dbcb}.option:hover,.option[aria-pressed=true]{background:#dcebd6;border-color:#619575}.feedback{background:#e0ebdb;color:#234b36}.history{color:#52675d}.foot{border-color:#d7dfd2;color:#65776c}.login{max-width:540px;padding-top:10vh}.login h1{font:normal 52px Georgia,serif}.login input{background:#f6f7f0;color:#1e372b;border-color:#cbd7c6}.error{color:#923c30}.learning-note{font-size:11px;color:#65776c;padding:8px 0}.chat-active .hero{min-height:0;padding:18px 25px;grid-template-columns:1fr}.chat-active .hero h1{font-size:34px;margin:5px 0}.chat-active .hero-art,.chat-active .hero-index,.chat-active .hero p{display:none}.chat-active .studio{margin-top:20px}.chat-active .conversation{max-height:58vh}.mode-row{display:flex;gap:7px;flex-wrap:wrap}.mode-row label{font-size:11px;color:var(--muted)}\n@media(max-width:850px){.studio{grid-template-columns:1fr}.hero{padding:25px;min-height:200px;grid-template-columns:1.5fr .7fr}.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}.hero-index{margin-top:15px}.main{padding-top:20px}.hero-art{max-height:180px}.chat-active .workflow{display:none}}@media(max-width:520px){.hero{grid-template-columns:1fr;padding:23px;min-height:0}.hero h1{font-size:44px}.hero-art{display:none}.tiles{grid-template-columns:1fr}.studio-title h2,.tools-heading h2{font-size:25px}.tools-heading span{display:none}.account{font-size:11px}.main{padding-inline:14px}.composer .row{gap:6px}.bar{padding:12px 14px}.feature-case strong{font-size:25px}}\n</style>\n{% endraw %}</head><body data-account="{{ session.get(\'user_id\', \'\') }}">{% if login %}<div class="login"><div class="brand"><span class="mark">A</span> AEGIS</div><p class="kicker" style="margin-top:45px">Medical intelligence</p><h1>A new way to learn medicine.</h1><p class="muted">Your clinical reasoning, simulation and research workspace.</p><form class="panel" method="post" action="/login">{% for msg in get_flashed_messages() %}<p class="error" role="alert">{{ msg }}</p>{% endfor %}<label>Username<input name="username" autocomplete="username" required></label><label>Password<input name="password" type="password" autocomplete="current-password" required></label><button class="button primary" type="submit">Sign in</button></form><p class="muted">Educational use only. No real patient information.</p></div>{% else %}<div class="shell"><header class="bar"><a class="brand" href="/workspace"><span class="mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M12 3 3 20h18L12 3Z M7 14h10 M12 8v12"/></svg></span>AEGIS</a><nav aria-label="Main navigation"><button class="nav" data-view="home" aria-current="page">Lyra</button><button class="nav" data-view="hospital">Hospital</button><button class="nav" data-view="tools">Workspace</button></nav><div class="account"><a href="/settings">Settings</a><a href="/logout">Sign out</a></div></header><main class="main">\n<section id="view-home"><div class="hero"><div class="hero-copy"><div class="kicker">AEGIS / CLINICAL INTELLIGENCE STUDIO</div><h1 id="greeting">Medicine,<br>made clear.</h1><p>Work through a clinical question, examine a patient or explore the physiology behind a finding.</p><div class="hero-index">01 — THINK &nbsp; / &nbsp; 02 — PRACTICE &nbsp; / &nbsp; 03 — DISCOVER</div></div><span id="orb" hidden></span><svg class="hero-art" viewBox="0 0 420 240" role="img" aria-label="Abstract electrocardiography and clinical data"><defs><pattern id="graphpaper" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M20 0H0V20" stroke="#d1e5b5" stroke-opacity=".15" fill="none"/></pattern></defs><rect x="10" y="14" width="390" height="212" fill="url(#graphpaper)"/><g fill="none" stroke="#b9d8a1" stroke-width="1.4"><path d="M10 148h45l9-8 10 8h25l11-20 9 51 13-113 12 82h34l17-12 10 12h40l8-8 11 8h18l12-20 8 50 12-109 12 79h28l17-12 12 12h27"/><circle cx="286" cy="82" r="46" stroke-opacity=".6"/><circle cx="286" cy="82" r="59" stroke-opacity=".25"/><path d="M263 82h46m-23-23v46" stroke-opacity=".6"/></g><g font-family="monospace" font-size="10" fill="#d1e5b5"><text x="16" y="33">01 / SIGNAL &amp; REASONING</text><text x="18" y="213">ILLUSTRATIVE TRACE</text><text x="331" y="213">AEGIS STUDIO</text></g></svg></div><div class="studio"><div class="chat"><div class="studio-title"><h2>Ask Lyra</h2><span>Medical study partner</span></div><div id="conversation" class="conversation" aria-live="polite" hidden></div><form id="chat-form" class="composer"><textarea id="prompt" maxlength="4000" placeholder="Ask Lyra a medical question or open a tool…" aria-label="Message Lyra" required></textarea><div class="row between"><div class="row"><select id="mode" class="mode" aria-label="Assistant mode"><option value="local">Local tutor · free</option><option value="gemini" disabled>Gemini · cloud AI</option><option value="groq" disabled>Groq · cloud AI</option><option value="openai" disabled>OpenAI · cloud AI</option></select><select id="answer-style" class="mode" aria-label="Answer style"><option value="deep">Teach me</option><option value="brief">Quick answer</option><option value="quiz">Active recall</option></select><button type="button" id="mic" class="button plain" aria-label="Speak to Lyra">◉ Voice</button><button type="button" id="speak" class="button plain" aria-pressed="false">Audio off</button></div><div class="row"><button type="button" id="reset" class="button plain">New chat</button><button id="send" class="button primary" type="submit">Ask Lyra ↑</button></div></div></form><div class="status" id="chat-status" role="status">Local tutor ready. Cloud AI sends your study question to the selected provider. Do not enter patient or personal data.</div><div class="chips"><button class="chip" data-prompt="Explain heart failure">Heart failure</button><button class="chip" data-prompt="How do I interpret an ABG?">Interpret an ABG</button><button class="chip" data-prompt="Explain diabetic ketoacidosis">DKA explained</button><button class="chip" data-prompt="Explain sensitivity and specificity">EBM basics</button><button class="chip" data-prompt="Anion gap Na 140 Cl 104 HCO3 12">Anion gap calculator</button></div></div><aside class="workflow"><div class="studio-title"><h2>On the wards</h2><span>Fictional cases</span></div><button class="feature-case" id="featured-case"><small>CASE 01 / CARDIOLOGY</small><strong>Chest discomfort in a 58-year-old.</strong><p>Take the history, reveal the ECG findings and build a differential.</p><div class="case-strip"><span><b>104</b> HR / min</span><span><b>138/86</b> BP</span><span><b>96%</b> SpO2</span></div><span>Start encounter →</span></button><p class="learning-note">Educational simulation only. No real patient information.</p></aside></div><div class="tools-heading"><h2>Explore the studio</h2><span>Choose a workspace</span></div><div class="tiles"><a class="tile" href="/dashboard?open=academy"><svg viewBox="0 0 24 24"><path d="m2 9 10-5 10 5-10 5L2 9Zm4 2v6c4 4 8 4 12 0v-6m4-2v7"/></svg><strong>Medical Academy</strong><small>Practice respiratory MCQs and OSCE stations.</small><span class="go">Start learning →</span></a><a class="tile" href="/dashboard?open=research"><svg viewBox="0 0 24 24"><path d="M9 3h6M10 3v7L4 20h16l-6-10V3M8 15h8"/></svg><strong>Research Studio</strong><small>Explore synthetic physiology data and experiments.</small><span class="go">Open studio →</span></a><a class="tile" href="/dashboard"><svg viewBox="0 0 24 24"><path d="M2 12h5l3-8 4 16 3-8h5"/></svg><strong>AeroLung</strong><small>Your existing respiratory simulation and mechanics.</small><span class="go">Open simulator →</span></a></div></section>\n<section id="view-hospital" hidden><div class="viewhead"><div class="kicker">AEGIS / Clinical encounters</div><h1>Virtual Hospital</h1><p>Work through fictional patient encounters across specialties. Reveal history, examination and investigations, then commit to a diagnosis.</p></div><div id="case-list" class="cases"></div><div id="encounter" hidden><div class="row between" style="margin-bottom:14px"><button id="back-cases" class="button">← All patients</button><span class="muted" id="case-count"></span></div><div class="casegrid"><div class="panel"><div class="kicker" id="case-spec"></div><h2 id="case-title" style="margin-top:9px"></h2><p id="case-intro"></p><div class="vitals" id="vitals"></div><p class="muted">Fictional data, not a real patient.</p></div><div class="panel"><h2>Clinical workup</h2><div class="row" id="clue-buttons"><button class="button" data-clue="history">History</button><button class="button" data-clue="exam">Examination</button><button class="button" data-clue="tests">Investigations</button></div><div id="clues" aria-live="polite"><p class="empty">Choose an assessment to reveal its findings.</p></div><h2 style="margin-top:22px">Most likely diagnosis</h2><div class="options" id="options"></div><button id="submit-case" class="button primary" disabled>Commit diagnosis</button><div id="feedback" class="feedback" role="status" hidden></div></div></div></div><p class="history" id="progress"></p><a class="button" href="/dashboard?open=icu">Open respiratory Virtual ICU →</a></section>\n<section id="view-tools" hidden><div class="viewhead"><div class="kicker">AEGIS / Workspace</div><h1>Specialized tools</h1><p>Simulation, learning and research tools. Choose a module to begin.</p></div><div class="workspace-grid" id="tool-grid"></div></section>\n<footer class="foot"><span>AEGIS · Learning environment</span><span>Simulated cases only. Do not enter real patient data. Not clinical decision support.</span></footer></main></div>{% raw %}<script>\n(()=>{\'use strict\';const $=id=>document.getElementById(id), el=(tag,text,cls)=>{let e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};const h=new Date().getHours();let active=\'home\';function view(name){if(![\'home\',\'hospital\',\'tools\'].includes(name))return;active=name;[\'home\',\'hospital\',\'tools\'].forEach(n=>$(\'view-\'+n).hidden=n!==name);document.querySelectorAll(\'.nav\').forEach(n=>n.dataset.view===name?n.setAttribute(\'aria-current\',\'page\'):n.removeAttribute(\'aria-current\'));window.scrollTo(0,0)}document.querySelectorAll(\'[data-view]\').forEach(b=>b.addEventListener(\'click\',()=>view(b.dataset.view)));\nconst tools=[[\'Respiratory simulator\',\'Physiology, ABG and gas exchange.\',\'\'],[\'Mechanics laboratory\',\'Pressure, flow and volume waveforms.\',\'mechanics\'],[\'Disease library\',\'26 respiratory models and pathophysiology.\',\'disease\'],[\'Virtual ICU\',\'Respiratory cases with scripted progression.\',\'icu\'],[\'Examination academy\',\'Respiratory MCQs, timed practice and OSCEs.\',\'academy\'],[\'Research studio\',\'Synthetic parameter sweeps, charts and exports.\',\'research\'],[\'Telemetry & ABG\',\'Review respiratory metrics.\',\'analytics\'],[\'Simulation history\',\'Review prior simulation runs.\',\'history\'],[\'Clinical protocols\',\'Educational respiratory references.\',\'protocols\']];for(const [title,desc,key] of tools){const a=el(\'a\',undefined,\'tile\');a.href=\'/dashboard\'+(key?\'?open=\'+key:\'\');a.append(el(\'strong\',title),el(\'small\',desc),el(\'span\',\'Open →\',\'go\'));$(\'tool-grid\').append(a)}\nlet history=[],busy=false,speech=false;function inline(parent,line){for(const part of line.split(/(\\*\\*[^*]+\\*\\*|`[^`]+`)/g)){if(part.startsWith(\'**\')&&part.endsWith(\'**\'))parent.append(el(\'strong\',part.slice(2,-2)));else if(part.startsWith(\'`\')&&part.endsWith(\'`\'))parent.append(el(\'code\',part.slice(1,-1)));else parent.append(document.createTextNode(part))}}function format(parent,text){let list=null;for(const line of text.split(\'\\n\')){if(!line.trim()){list=null;continue}if(/^#{1,6}\\s/.test(line)){list=null;const n=el(\'h3\');inline(n,line.replace(/^#{1,6}\\s+/,\'\'));parent.append(n)}else if(/^\\s*[-*•]\\s/.test(line)){if(!list){list=el(\'ul\');parent.append(list)}const n=el(\'li\');inline(n,line.replace(/^\\s*[-*•]\\s+/,\'\'));list.append(n)}else{list=null;const n=el(\'p\');inline(n,line);parent.append(n)}}}function add(role,content,mode,provider){const n=el(\'div\',undefined,\'msg \'+role);n.append(el(\'div\',role===\'user\'?\'YOU\':(\'LYRA · \'+(mode===\'ai\'?(provider||\'AI\').toUpperCase():mode===\'local_fallback\'?\'LOCAL FALLBACK\':\'LOCAL TUTOR\')),\'speaker\'));const body=el(\'div\');if(role===\'assistant\')format(body,content);else body.textContent=content;n.append(body);if(role===\'assistant\'){const actions=el(\'div\',undefined,\'msg-actions\'),copy=el(\'button\',\'Copy answer\'),follow=el(\'button\',\'Ask a follow-up\');copy.type=follow.type=\'button\';copy.onclick=async()=>{try{await navigator.clipboard.writeText(content);copy.textContent=\'Copied\'}catch(e){copy.textContent=\'Copy unavailable\'}};follow.onclick=()=>{$(\'prompt\').focus()};actions.append(copy,follow);n.append(actions)}$(\'conversation\').append(n);$(\'conversation\').hidden=false;document.body.classList.add(\'chat-active\');$(\'conversation\').scrollTop=$(\'conversation\').scrollHeight}function say(text){if(!speech||!(\'speechSynthesis\'in window))return;window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text.slice(0,2000));u.rate=1;window.speechSynthesis.speak(u)}$(\'speak\').onclick=()=>{speech=!speech;$(\'speak\').textContent=speech?\'Audio on\':\'Audio off\';$(\'speak\').setAttribute(\'aria-pressed\',String(speech));if(!speech&&\'speechSynthesis\'in window)window.speechSynthesis.cancel()};const Rec=window.SpeechRecognition||window.webkitSpeechRecognition;if(!Rec){$(\'mic\').disabled=true;$(\'mic\').title=\'Voice recognition unavailable in this browser\'}else{$(\'mic\').onclick=()=>{try{const r=new Rec();r.lang=\'en-US\';r.onstart=()=>{$(\'mic\').textContent=\'Listening…\';$(\'mic\').disabled=true};r.onresult=e=>{$(\'prompt\').value=e.results[0][0].transcript;$(\'prompt\').focus()};r.onerror=()=>{$(\'chat-status\').textContent=\'Voice recognition unavailable or permission denied.\'};r.onend=()=>{$(\'mic\').textContent=\'◉ Voice\';$(\'mic\').disabled=false};r.start()}catch(e){$(\'chat-status\').textContent=\'Could not start microphone.\'}}}\nfunction command(text){let q=text.toLowerCase().replace(/^hey lyra[, ]*/,\'\').trim();if(!/^(open|enter|launch|go to|start)\\b/.test(q))return false;if(/hospital|clinical encounter/.test(q)){view(\'hospital\');return true}if(/workspace|all tools/.test(q)){view(\'tools\');return true}let key=/research/.test(q)?\'research\':/academy|exam|osce/.test(q)?\'academy\':/mechanics|waveform/.test(q)?\'mechanics\':/disease library/.test(q)?\'disease\':/virtual icu|intensive care/.test(q)?\'icu\':/telemetry|abg/.test(q)?\'analytics\':/simulator|aerolung/.test(q)?\'\':null;if(key!==null){location.href=\'/dashboard\'+(key?\'?open=\'+key:\'\');return true}return false}\n$(\'chat-form\').onsubmit=async e=>{e.preventDefault();let message=$(\'prompt\').value.trim();if(!message||busy)return;$(\'prompt\').value=\'\';if(command(message))return;add(\'user\',message);busy=true;$(\'send\').disabled=$(\'reset\').disabled=true;$(\'orb\').classList.add(\'busy\');$(\'chat-status\').textContent=\'Lyra is preparing a response…\';try{const r=await fetch(\'/api/lyra/chat\',{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify({message,history:history.slice(-12),workspace:\'aegis\',provider:$(\'mode\').value,style:$(\'answer-style\').value,local_only:$(\'mode\').value===\'local\'})});if(r.status===401){location.href=\'/\';return}const d=await r.json();if(!r.ok||!d.reply)throw Error(\'Request failed\');add(\'assistant\',d.reply,d.mode,d.provider);history.push({role:\'user\',content:message},{role:\'assistant\',content:d.reply});history=history.slice(-12);$(\'chat-status\').textContent=d.notice||(d.mode===\'ai\'?(\'AI response · \'+d.provider+\' / \'+d.model+\' · provider quota applies.\'):\'Local tutor · no API usage.\');say(d.reply)}catch(e){$(\'chat-status\').textContent=\'Could not reach Lyra. Try again or reload the page.\'}finally{busy=false;$(\'send\').disabled=$(\'reset\').disabled=false;$(\'orb\').classList.remove(\'busy\')}};$(\'reset\').onclick=()=>{history=[];$(\'conversation\').replaceChildren();$(\'conversation\').hidden=true;document.body.classList.remove(\'chat-active\');$(\'prompt\').value=\'\';$(\'chat-status\').textContent=\'New conversation started.\';if(\'speechSynthesis\'in window)window.speechSynthesis.cancel()};$(\'prompt\').addEventListener(\'keydown\',e=>{if(e.key===\'Enter\'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$(\'chat-form\').requestSubmit()}});document.querySelectorAll(\'[data-prompt]\').forEach(b=>b.onclick=()=>{$(\'prompt\').value=b.dataset.prompt;$(\'chat-form\').requestSubmit()});fetch(\'/api/lyra/status\').then(r=>r.json()).then(d=>{const p=d.providers||{};for(const o of $(\'mode\').options){if(o.value!==\'local\')o.disabled=!p[o.value]}if(!busy&&$(\'mode\').value===\'local\'&&p[d.default_provider])$(\'mode\').value=d.default_provider;$(\'chat-status\').textContent=d.ai_enabled?\'Cloud key configured · \'+$(\'mode\').selectedOptions[0].textContent+\'. Free quota depends on your project. Use fictional study questions only.\':\'Local tutor ready. No enabled cloud API key.\'}).catch(()=>{});\nconst cases=[{spec:\'Cardiology\',title:\'Chest discomfort\',intro:\'A 58-year-old presents with central pressure-like chest discomfort and nausea.\',v:{HR:\'104 bpm\',BP:\'138/86\',SpO2:\'96%\',RR:\'20/min\'},history:\'Pain began at rest 45 minutes ago, radiates to the left arm and is associated with sweating.\',exam:\'Cool, clammy skin. Heart sounds normal; no reproducible chest-wall tenderness.\',tests:\'ECG shows ST elevation in leads II, III and aVF, with reciprocal ST depression in I and aVL.\',options:[\'Acute pericarditis\',\'Inferior ST-elevation myocardial infarction\',\'Stable angina\',\'Costochondritis\'],correct:1,why:\'Regional ST elevation and reciprocal changes with ischemic symptoms support inferior STEMI. In real practice this is a time-critical emergency requiring immediate medical assessment.\'},{spec:\'Neurology\',title:\'Sudden weakness\',intro:\'A 68-year-old develops difficulty speaking and weakness of the right arm.\',v:{HR:\'90 bpm\',BP:\'172/94\',SpO2:\'98%\',Glucose:\'108 mg/dL\'},history:\'Symptoms began suddenly 40 minutes ago. No witnessed seizure. History of hypertension.\',exam:\'Right facial and arm weakness, expressive aphasia; legs less affected.\',tests:\'Noncontrast head CT shows no acute intracranial hemorrhage. Bedside glucose is normal.\',options:[\'Left middle cerebral artery ischemic stroke\',\'Right cerebellar infarction\',\'Hypoglycemia\',\'Peripheral facial nerve palsy\'],correct:0,why:\'Dominant hemisphere language impairment plus contralateral face and arm weakness localize to the left MCA territory. A normal early noncontrast CT does not exclude ischemic stroke. Real suspected stroke requires immediate emergency assessment.\'},{spec:\'Endocrinology\',title:\'Vomiting and thirst\',intro:\'A 21-year-old with type 1 diabetes presents with vomiting, thirst and deep breathing.\',v:{HR:\'120 bpm\',BP:\'98/64\',RR:\'30/min\',Glucose:\'410 mg/dL\'},history:\'Missed several insulin doses during an intercurrent illness; polyuria and abdominal pain.\',exam:\'Dry mucous membranes, tachycardia and deep rapid respirations.\',tests:\'pH 7.18, bicarbonate 9 mmol/L, elevated beta-hydroxybutyrate, high anion gap.\',options:[\'Hyperosmolar state without ketosis\',\'Primary respiratory alkalosis\',\'Diabetic ketoacidosis\',\'Diabetes insipidus\'],correct:2,why:\'Hyperglycemia, ketosis and metabolic acidosis are characteristic of DKA. Deep rapid breathing is compensation for metabolic acidosis. This requires urgent clinical evaluation in real life.\'},{spec:\'Respiratory medicine\',title:\'Sudden breathlessness\',intro:\'A 46-year-old presents with sudden dyspnea and pleuritic chest pain after prolonged immobilization.\',v:{HR:\'116 bpm\',BP:\'118/76\',SpO2:\'91%\',RR:\'28/min\'},history:\'Recent orthopedic surgery with limited mobility. No fever or productive cough.\',exam:\'Tachypnea, clear lung fields and unilateral calf swelling.\',tests:\'CT pulmonary angiography shows a filling defect in a segmental pulmonary artery.\',options:[\'Acute asthma\',\'Pulmonary embolism\',\'Lobar pneumonia\',\'Acute pulmonary fibrosis\'],correct:1,why:\'The risk factors, acute symptoms, unilateral calf findings and arterial filling defect support pulmonary embolism. Pulmonary arterial obstruction increases dead-space ventilation. Real suspected PE needs urgent clinical assessment.\'},{spec:\'Hematology\',title:\'Persistent fatigue\',intro:\'A 32-year-old reports progressive fatigue and exertional breathlessness.\',v:{HR:\'96 bpm\',BP:\'112/72\',Hb:\'8.9 g/dL\',MCV:\'70 fL\'},history:\'Heavy menstrual bleeding and craving ice. No known chronic inflammatory illness.\',exam:\'Conjunctival pallor, no jaundice or splenomegaly.\',tests:\'Low ferritin, low transferrin saturation and increased total iron-binding capacity.\',options:[\'Vitamin B12 deficiency\',\'Autoimmune hemolysis\',\'Iron deficiency anemia\',\'Polycythemia vera\'],correct:2,why:\'Microcytosis, low ferritin and increased iron-binding capacity strongly support iron deficiency. The history suggests blood loss, which should be investigated in a real patient.\'},{spec:\'Nephrology\',title:\'Dark urine and swelling\',intro:\'A 19-year-old develops periorbital swelling and cola-colored urine.\',v:{HR:\'82 bpm\',BP:\'156/96\',Cr:\'1.8 mg/dL\',SpO2:\'98%\'},history:\'Sore throat two weeks earlier. Reduced urine output over the last several days.\',exam:\'Periorbital edema and mild dependent edema.\',tests:\'Urinalysis: red blood cell casts and proteinuria; low C3; elevated antistreptolysin O titer.\',options:[\'Poststreptococcal glomerulonephritis\',\'Uncomplicated cystitis\',\'Minimal change disease\',\'Prerenal azotemia alone\'],correct:0,why:\'A nephritic presentation with RBC casts, reduced complement and preceding streptococcal infection supports poststreptococcal glomerulonephritis.\'}];let current=null,selected=-1,done=false,revealed=new Set(),scores={};const storageKey=\'aegis-encounters-v1-\'+document.body.dataset.account;try{scores=JSON.parse(localStorage.getItem(storageKey)||\'{}\')||{}}catch(e){}function progress(){const vals=Object.values(scores);$(\'progress\').textContent=vals.length?`Completed ${vals.length} of ${cases.length} cases · Latest correct diagnoses: ${vals.filter(Boolean).length}/${vals.length}`:\'No encounters completed yet.\'}progress();$(\'featured-case\').onclick=()=>{view(\'hospital\');openCase(0)};cases.forEach((c,i)=>{const b=el(\'button\',undefined,\'casecard\');b.append(el(\'span\',c.spec,\'spec\'),el(\'strong\',c.title),el(\'span\',c.intro),el(\'span\',\'Review encounter →\',\'go\'));b.onclick=()=>openCase(i);$(\'case-list\').append(b)});function openCase(i){current=i;selected=-1;done=false;revealed=new Set();const c=cases[i];$(\'case-list\').hidden=true;$(\'encounter\').hidden=false;$(\'case-count\').textContent=`Patient ${i+1} / ${cases.length}`;$(\'case-spec\').textContent=c.spec;$(\'case-title\').textContent=c.title;$(\'case-intro\').textContent=c.intro;$(\'vitals\').replaceChildren();Object.entries(c.v).forEach(([k,v])=>{let n=el(\'div\',undefined,\'vital\');n.append(el(\'small\',k),el(\'strong\',v));$(\'vitals\').append(n)});$(\'clues\').replaceChildren(el(\'p\',\'Choose an assessment to reveal its findings.\',\'empty\'));document.querySelectorAll(\'[data-clue]\').forEach(b=>b.disabled=false);$(\'options\').replaceChildren();c.options.forEach((v,j)=>{let b=el(\'button\',v,\'option\');b.setAttribute(\'aria-pressed\',\'false\');b.onclick=()=>{if(done)return;selected=j;[...$(\'options\').children].forEach((a,k)=>a.setAttribute(\'aria-pressed\',String(k===j)));$(\'submit-case\').disabled=false};$(\'options\').append(b)});$(\'submit-case\').disabled=true;$(\'feedback\').hidden=true;window.scrollTo(0,0)}document.querySelectorAll(\'[data-clue]\').forEach(b=>b.onclick=()=>{if(current===null||revealed.has(b.dataset.clue))return;const k=b.dataset.clue;revealed.add(k);if(revealed.size===1)$(\'clues\').replaceChildren();const n=el(\'div\',undefined,\'clue\');n.append(el(\'strong\',b.textContent),el(\'p\',cases[current][k]));$(\'clues\').append(n);b.disabled=true});$(\'submit-case\').onclick=()=>{if(done||selected<0||current===null)return;done=true;const c=cases[current],ok=selected===c.correct;scores[current]=ok;try{localStorage.setItem(storageKey,JSON.stringify(scores))}catch(e){}$(\'feedback\').textContent=(ok?\'Correct diagnosis.\':\'Review: \'+c.options[c.correct])+ \'\\n\\n\'+c.why;$(\'feedback\').hidden=false;$(\'submit-case\').disabled=true;[...$(\'options\').children].forEach(b=>b.disabled=true);progress()};$(\'back-cases\').onclick=()=>{$(\'case-list\').hidden=false;$(\'encounter\').hidden=true;current=null};\n})();</script>{% endraw %}{% endif %}</body></html>\n'

@app.route("/workspace")
def aegis_workspace():
    if not _login_required():
        return redirect(url_for("index"))
    return render_template_string(AEGIS_HTML, login=False)

DASHBOARD_HTML = DASHBOARD_HTML.replace("</body>", "{% raw %}<style>.aegis-return{display:block;margin:0 10px 12px;padding:10px 12px;border-radius:8px;background:#232d49;color:#d5e0ff!important;text-decoration:none;font-size:12px;font-weight:650}.aegis-return:hover{background:#36446a}</style><script>(function(){function init(){const side=document.getElementById('final-sidebar');if(side&&!document.getElementById('aegis-return')){const a=document.createElement('a');a.id='aegis-return';a.className='aegis-return';a.href='/workspace';a.textContent='← Back to AEGIS';side.prepend(a)}const key=new URLSearchParams(location.search).get('open');if(['academy','research','analytics','protocols','history','dashboard'].includes(key)&&typeof window.aeroNav==='function')window.aeroNav(key);if(['mechanics','disease','icu','lyra','tools'].includes(key)&&typeof window.aeroModule==='function')window.aeroModule(key)}if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init()})();</script>{% endraw %}" + "</body>", 1)

# AEGIS V2: provider adapter, scoped conversational local tutor and calculators.
import re as _re2
import time as _time2
import threading as _thread2
_LYRA_COOLDOWN = {}
_LYRA_LOCK = _thread2.Lock()
_LYRA_LAST = {}
_LYRA_TOPICS = {
 'asthma': ('Asthma', 'Variable airflow obstruction caused by airway inflammation and bronchial hyperresponsiveness.', 'Bronchoconstriction and mucus increase airway resistance, especially during expiration. This can cause air trapping and an increased work of breathing.', 'Variable wheeze, cough, chest tightness and reversible airflow limitation support asthma. Spirometry with bronchodilator testing helps demonstrate variability.', 'COPD is more often associated with persistent airflow obstruction and exposure history; asthma has more variable symptoms and airflow.', 'Why is expiration particularly difficult? Narrow airways and dynamic compression increase expiratory resistance.'),
 'copd': ('COPD', 'Persistent airflow obstruction due to airway and/or alveolar abnormalities.', 'Small-airway disease and loss of elastic recoil impede expiratory flow, causing air trapping and hyperinflation.', 'Consider exposure history, chronic dyspnea and post-bronchodilator spirometry.', 'Emphysema destroys alveolar walls; chronic bronchitis is a clinical syndrome of chronic productive cough.', 'Why can compliance increase in emphysema? Loss of elastic recoil makes the lung easier to inflate but harder to empty.'),
 'ards': ('ARDS', 'Acute inflammatory lung injury with permeability edema and impaired oxygenation.', 'Alveolar-capillary injury causes protein-rich edema, surfactant dysfunction and collapse, reducing compliance and increasing shunt.', 'Acute onset, bilateral opacities and hypoxemia not fully explained by cardiac failure or fluid overload are important diagnostic features.', 'Cardiogenic edema is driven primarily by increased hydrostatic pressure, whereas ARDS involves increased permeability.', 'Why is oxygenation impaired? Perfusion through collapsed or flooded alveoli creates a shunt.'),
 'heart failure': ('Heart failure', 'A syndrome of impaired cardiac filling and/or ejection.', 'Raised filling pressures cause congestion; reduced effective perfusion can activate sympathetic and renin–angiotensin–aldosterone pathways.', 'Dyspnea, orthopnea, edema, natriuretic peptides and echocardiography help characterize the syndrome.', 'HFrEF has reduced ejection fraction; HFpEF has preserved ejection fraction with abnormal filling and/or increased filling pressures.', 'Why does orthopnea occur? Recumbency redistributes fluid centrally and can worsen pulmonary congestion.'),
 'myocardial infarction': ('Myocardial infarction', 'Acute myocardial injury with evidence of myocardial ischemia.', 'Coronary plaque rupture or erosion may trigger thrombosis, causing ischemia and myocyte necrosis; supply-demand mismatch is another mechanism.', 'Interpret symptoms, ECG, and serial troponin together. A troponin elevation alone does not establish MI.', 'STEMI is an ECG-based urgent presentation; NSTEMI has ischemic myocardial injury without persistent diagnostic ST elevation.', 'Why does troponin rise? Injured cardiomyocytes release cardiac troponin into the circulation.'),
 'dka': ('Diabetic ketoacidosis', 'Ketosis and metabolic acidosis caused by inadequate effective insulin, usually with hyperglycemia.', 'Insulin deficiency drives lipolysis and hepatic ketogenesis. Hyperglycemia promotes osmotic diuresis; acidosis stimulates deep breathing.', 'Check ketones, pH, bicarbonate, glucose and electrolytes in a fictional case. Euglycemic DKA can occur.', 'HHS usually features profound hyperosmolality with less prominent ketosis and acidosis; overlap exists.', 'Why can potassium be normal or high despite total body depletion? Insulin deficiency and acidosis shift potassium extracellularly while urinary loss depletes stores.'),
 'stroke': ('Stroke', 'Acute neurological dysfunction from cerebral ischemia or hemorrhage.', 'Vessel occlusion interrupts perfusion; hemorrhage injures tissue and can raise intracranial pressure.', 'Sudden focal signs require urgent assessment in real life. Brain imaging distinguishes hemorrhage from ischemic stroke; early CT may not show ischemia.', 'A dominant MCA lesion can cause aphasia with contralateral face/arm weakness; posterior circulation lesions may produce ataxia or visual symptoms.', 'Why is glucose checked? Hypoglycemia can mimic focal neurological deficits.'),
 'pulmonary embolism': ('Pulmonary embolism', 'Obstruction of pulmonary arterial flow, most often by thrombus.', 'Ventilated but underperfused alveoli increase dead space. Large emboli raise right ventricular afterload.', 'Clinical probability guides diagnostic testing; D-dimer and imaging have different roles depending on probability.', 'Pneumonia often involves fever and focal inflammatory findings; PE may have abrupt dyspnea, pleuritic pain and risk factors for thrombosis.', 'Why may PaCO2 be low? Hyperventilation can outweigh increased dead space early in PE.'),
 'iron deficiency anemia': ('Iron deficiency anemia', 'Insufficient iron for hemoglobin synthesis.', 'Reduced heme synthesis results in small, poorly hemoglobinized red cells.', 'Low ferritin supports iron depletion; inflammation can raise ferritin. Transferrin saturation and the clinical context help interpretation.', 'Anemia of inflammation often has low circulating iron with normal or elevated ferritin; thalassemia can also produce microcytosis.', 'Why does TIBC often rise? The liver produces more transferrin in iron deficiency.'),
 'acute kidney injury': ('Acute kidney injury', 'Acute decline in kidney function identified by creatinine and/or urine-output changes.', 'Prerenal hypoperfusion, intrinsic injury and urinary obstruction are major mechanistic categories.', 'Review trends, volume status, exposures, urine sediment and potential obstruction.', 'Prerenal AKI begins with reduced perfusion; intrinsic AKI involves renal tissue injury; postrenal AKI involves outflow obstruction.', 'Why may creatinine lag behind injury? It takes time for creatinine to accumulate after filtration falls.'),
 'nephritic syndrome': ('Nephritic syndrome', 'Glomerular inflammation causing hematuria, variable proteinuria and impaired filtration.', 'Inflammation disrupts the glomerular capillary barrier, allowing red cells to enter urine and reducing GFR.', 'Dysmorphic RBCs, RBC casts, hypertension, edema and creatinine changes suggest a glomerular process.', 'Nephrotic syndrome is dominated by heavy proteinuria, hypoalbuminemia and edema.', 'Why do RBC casts matter? They form within tubules and support renal parenchymal bleeding, especially glomerular disease.'),
 'sepsis': ('Sepsis', 'Life-threatening organ dysfunction due to a dysregulated host response to infection.', 'Inflammation, endothelial dysfunction, vasodilation and altered microcirculatory flow can impair tissue oxygen delivery and utilization.', 'Recognize possible infection plus organ dysfunction; real suspected sepsis needs urgent assessment.', 'Sepsis is not synonymous with bacteremia; septic shock is a severe circulatory and metabolic subset.', 'Why can lactate rise? Hypoperfusion, adrenergic stimulation and altered metabolism may all contribute.'),
 'respiratory acidosis': ('Respiratory acidosis', 'Primary elevation of PaCO2 that lowers pH.', 'Alveolar ventilation is inadequate relative to CO2 production. Carbonic acid increases hydrogen ion concentration.', 'Look at pH, PaCO2 and bicarbonate, then assess compensation and possible mixed disorders.', 'Metabolic acidosis has a primary bicarbonate decrease, with compensatory hyperventilation.', 'Why does chronic respiratory acidosis have higher bicarbonate? Renal compensation increases acid excretion and bicarbonate retention.'),
 'metabolic acidosis': ('Metabolic acidosis', 'Primary reduction in bicarbonate that lowers pH.', 'Acid accumulation or bicarbonate loss reduces buffer capacity; ventilation increases as compensation.', 'Calculate the anion gap and compare PaCO2 to expected respiratory compensation. Consider mixed disorders.', 'High-gap acidosis reflects unmeasured anions; normal-gap acidosis often reflects bicarbonate loss or impaired renal acid excretion.', 'What is Winter’s formula? Expected PaCO2 = 1.5 × bicarbonate + 8, approximately ±2 mmHg.'),
 'atrial fibrillation': ('Atrial fibrillation', 'Disorganized atrial electrical activity with irregular ventricular response.', 'Loss of coordinated atrial contraction and variable AV conduction produce an irregular rhythm.', 'ECG typically shows irregularly irregular RR intervals and no consistent discrete P waves.', 'Atrial flutter has organized atrial activity, often with a sawtooth pattern; ventricular response may be regular or irregular.', 'Why is embolic risk increased? Blood stasis in the left atrium, especially its appendage, can promote thrombus formation.'),
 'sensitivity': ('Diagnostic test performance', 'Sensitivity measures detection of disease; specificity measures correct exclusion of disease.', 'Sensitivity = TP/(TP+FN); specificity = TN/(TN+FP). Predictive values depend on prevalence and the tested population.', 'Consider the reference standard, spectrum bias and the consequences of false results.', 'Sensitivity and specificity condition on disease status; PPV and NPV condition on test results.', 'Why does PPV usually fall with lower prevalence? False positives make up a larger share of positive tests.'),
}
_LYRA_ALIASES = {'stemi':'myocardial infarction','nstemi':'myocardial infarction','heart attack':'myocardial infarction','mi':'myocardial infarction','diabetic ketoacidosis':'dka','hfref':'heart failure','hfpef':'heart failure','aki':'acute kidney injury','glomerulonephritis':'nephritic syndrome','iron deficiency':'iron deficiency anemia','specificity':'sensitivity','predictive value':'sensitivity','afib':'atrial fibrillation','atrial fibrillation':'atrial fibrillation','emphysema':'copd'}
def _lyra_find_topic(q):
    for alias in sorted(_LYRA_ALIASES, key=len, reverse=True):
        if _re2.search(r'\b'+_re2.escape(alias)+r'\b',q): return _LYRA_ALIASES[alias]
    for key in sorted(_LYRA_TOPICS,key=len,reverse=True):
        if _re2.search(r'\b'+_re2.escape(key)+r'\b',q): return key
    return None

def _lyra_calculate(q):
    def n(keys):
        for k in keys:
            m=_re2.search(r'\b'+k+r'\s*(?:=|:|is)?\s*(-?\d+(?:\.\d+)?)',q)
            if m:
                v=float(m.group(1));return v if math.isfinite(v) else None
    if 'anion gap' in q:
        na,cl,h=n(['na','sodium']),n(['cl','chloride']),n(['hco3','bicarbonate'])
        if None in (na,cl,h):return 'Anion gap = Na − (Cl + HCO3), without potassium. For a worked example, enter: anion gap Na 140 Cl 104 HCO3 12. Albumin and lab reference intervals affect interpretation.'
        if not (80<=na<=200 and 40<=cl<=180 and 0<h<=60):return 'Those values are outside the calculator’s supported educational range. Check units (mmol/L).'
        return f'## Anion gap\nNa − (Cl + HCO3) = {na:g} − ({cl:g} + {h:g}) = **{na-cl-h:.1f} mmol/L**.\nInterpret with albumin and laboratory reference range; this alone does not identify a cause.'
    if 'winter' in q:
        h=n(['hco3','bicarbonate'])
        if h is None:return 'Winter’s formula estimates respiratory compensation in metabolic acidosis. Try: Winter formula HCO3 12.'
        if not 0<h<=45:return 'Enter a plausible bicarbonate in mmol/L.'
        a=1.5*h+8;return f'## Expected PaCO2\n1.5 × {h:g} + 8 = **{a:.1f} mmHg** (approximately {a-2:.1f}–{a+2:.1f}).\nCompare observed PaCO2 in a simulated metabolic acidosis case. Above the range suggests additional respiratory acidosis; below suggests respiratory alkalosis.'
    if 'p/f ratio' in q or 'pf ratio' in q:
        p,o=n(['pao2']),n(['fio2'])
        if None in (p,o):return None
        if 1<o<=100:o/=100
        if not 0.21<=o<=1 or not 0<p<=800:return 'Check PaO2 in mmHg and FiO2 as a fraction or percentage (21–100%).'
        return f'## P/F ratio\nPaO2 / FiO2 = {p:g} / {o:g} = **{p/o:.0f} mmHg**.\nThis describes oxygenation; it does not independently diagnose ARDS.'
    return None

def _lyra_v2_local(message, context, history, style):
    q=message.lower().replace('₂','2').replace('₃','3')
    calc=_lyra_calculate(q)
    if calc:return calc
    if any(x in q for x in ("current values","my values","simulator values","interpret values","explain values")):return _lyra_local_explanation(context)
    if "abg" in q and not _lyra_find_topic(q):return _lyra_local_reply(message,context)
    topic=_lyra_find_topic(q)
    follow=bool(_re2.search(r'\b(why|how|simpler|simplify|example|quiz|test me|compare|difference|mechanism|diagnos|explain more|clinical|remember|mnemonic)\b',q))
    if not topic and follow and len(q)<110:
        for item in reversed(history):
            if item['role']=='user':
                topic=_lyra_find_topic(item['content'].lower())
                if topic:break
    if not topic:return _aegis_local_reply(message,context) if not context.get('metrics') else _lyra_local_reply(message,context)
    name,short,mechanism,clinical,compare,quiz=_LYRA_TOPICS[topic]
    if 'quiz' in q or 'test me' in q or style=='quiz':
        question,_,answer=quiz.partition('?');return '## '+name+' · active recall\n'+question+'?\n\nTry answering aloud first.\n\n**Review:** '+answer.strip()
    if 'compare' in q or 'difference' in q:return '## '+name+' · curated comparison\n'+compare+'\n\nThis is the comparison in my local study guide, not a generated comparison of every condition you might name.'
    if 'simpl' in q:return '## '+name+' · in simple terms\n'+short+'\n\n'+mechanism
    if q.startswith('why') or 'mechanism' in q:return '## '+name+' · mechanism\n'+mechanism+'\n\n'+quiz
    if style=='brief':return '## '+name+'\n'+short+'\n\n'+mechanism
    return '## '+name+'\n'+short+'\n\n**Mechanism**\n'+mechanism+'\n\n**Clinical reasoning**\n'+clinical+'\n\n**Distinguish from**\n'+compare+'\n\n**Active recall**\n'+quiz



# Coordinated respiratory workspace: existing tools kept, no lung illustrations added.
AEGIS_RESPIRATORY_SKIN = r"""{% raw %}<style>
:root{--f-bg:#101e1b;--f-panel:#1a2b25;--f-line:#364c40;--f-text:#edf2e5;--f-muted:#bacabb;--f-accent:#c2df9c;--f-side:232px}body{background:var(--f-bg)!important}.f-sidebar{background:#14251e;border-right-color:#364c40}.f-brand strong{font-family:Georgia,serif;font-weight:400;letter-spacing:-.04em;font-size:26px}.f-mark{background:#c2df9c;color:#203b28}.f-top{background:#14251ef5;border-color:#364c40}.f-nav{color:#c3cfbd;border-radius:5px}.f-nav.active{background:#38543c;border-color:#526f48;color:#f2f7dd}.f-nav:hover{background:#283f30}.f-primary{background:#c2df9c;color:#172f22;border-color:#c2df9c}.f-secondary{background:#263d30;color:#e5eedb;border-color:#4c654d}.f-card,.glass-panel{border-radius:7px!important}.f-card{background:#1a2b25}.glass-input{background:#12241d!important;border-color:#48624c!important}.f-kicker{color:#c2df9c}.f-intro{background:#253c2d;border:1px solid #456047;border-radius:4px 28px 4px 4px;padding:26px 30px;align-items:center}.f-intro h1,.f-hero h2{font-family:Georgia,serif;font-weight:400;font-size:clamp(28px,4vw,48px);color:#f3f5df}.f-intro p{color:#c7d4bd}.f-hero{background:#253c2d;border-color:#456047}.f-stat{background:#13271e;border-color:#3f5842}.f-stat strong{color:#c2df9c}.f-option{background:#15291f;border-color:#3c5740}.f-option:hover,.f-option[aria-pressed=true]{background:#2e4833;border-color:#9aba82}.f-note{border-color:#a9ca86;background:#1e3728}.aegis-return{background:#334e37!important;color:#e5f3d7!important;border-radius:5px!important}#lyra-ultimate-launcher{background:#c2df9c!important;color:#1b3724!important;box-shadow:none!important}#lyra-ultimate-orb,.siri-orb{animation:none!important;box-shadow:none!important;background:#355747!important}#lyra-ultimate-card{background:#14251e!important;border-color:#47614b!important}#lyra-ultimate-orb{width:20px!important;height:20px!important;border-radius:5px!important}#lyra-ultimate-messages .lyra-ultimate-msg{font-size:14px;line-height:1.7} @media(max-width:700px){.f-intro{padding:18px;align-items:flex-start;flex-direction:column}}
</style>{% endraw %}"""
DASHBOARD_HTML = DASHBOARD_HTML.replace('</body>', AEGIS_RESPIRATORY_SKIN + '</body>', 1)
DASHBOARD_HTML = DASHBOARD_HTML.replace('Clinical workspace</h1>', 'Respiratory studio</h1>', 1)


# Unified warm respiratory palette: remap legacy UI colors in the assembled page.
import colorsys as _aero_colorsys

def _aero_warm_palette(html):
    # Utility classes appear both in HTML and in dynamic JS strings.
    families={"slate":"stone","blue":"emerald","cyan":"emerald","sky":"emerald","indigo":"lime","violet":"lime","purple":"lime","teal":"green"}
    html=_re2.sub(r"(?<![\w-])((?:bg|text|border|ring|from|via|to|fill|stroke|accent|decoration|outline|shadow)-)(slate|blue|cyan|sky|indigo|violet|purple|teal)(?=-[0-9])",lambda m:m[1]+families[m[2]],html)
    def color(m):
        raw=m[1]; rgb=tuple(int(raw[i:i+2],16)/255 for i in (0,2,4)); h,l,sat=_aero_colorsys.rgb_to_hls(*rgb)
        if not (0.44<=h<=0.83):return m[0]
        # Dark blue/slate surfaces become neutral olive; brighter cyan/purple accents remain distinct green/ochre.
        hue=(0.25 if h<0.59 else 0.20 if h<0.70 else 0.13)
        saturation=min(sat*.64,.49) if l>.35 else min(sat*.39,.26)
        out=_aero_colorsys.hls_to_rgb(hue,l,saturation)
        return "#"+"".join(f"{round(x*255):02x}" for x in out)+raw[6:]
    html=_re2.sub(r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6})(?![0-9a-fA-F\w-])",color,html)
    def rgb_color(m):
        values=[int(m[i]) for i in (2,3,4)]
        if any(x>255 for x in values):return m[0]
        h,l,sat=_aero_colorsys.rgb_to_hls(*(x/255 for x in values))
        if not .44<=h<=.83:return m[0]
        out=_aero_colorsys.hls_to_rgb(.25 if h<.59 else .20 if h<.70 else .13,l,min(sat*.6,.45) if l>.35 else min(sat*.4,.26))
        return m[1]+"("+", ".join(str(round(x*255)) for x in out)+(m[5] or "")+")"
    html=_re2.sub(r"(rgba?)\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(\s*,\s*[\d.]+)?\s*\)",rgb_color,html)
    return html

DASHBOARD_HTML=_aero_warm_palette(DASHBOARD_HTML)
DASHBOARD_HTML=DASHBOARD_HTML.replace("</body>", "\n{% raw %}<style>\n:root{--f-bg:#171914;--f-panel:#242820;--f-line:#3e4839;--f-text:#f5f1e7;--f-muted:#bec6b6;--f-accent:#d5e6ae;--f-side:224px;color-scheme:dark}\nbody{margin:0!important;background:var(--f-bg)!important;color:var(--f-text)!important;font-family:Inter,system-ui,sans-serif!important}\n.f-sidebar,.f-top{background:#20271e!important;border-color:#3e4839!important}.f-sidebar{padding-top:26px}.f-content{max-width:1500px;padding:32px clamp(16px,3vw,46px) 72px}.f-intro{background:#2c3b29!important;border:1px solid #526448!important;border-radius:18px!important;padding:30px!important;min-height:132px}.f-intro h1{font-size:clamp(34px,4vw,56px)!important;letter-spacing:-.055em}.f-intro p{max-width:680px;font-size:14px!important}.f-nav{border-radius:8px!important}.f-nav.active{background:#40553a!important;color:#f3f3df!important}.f-group{color:#b4bda6!important}.f-top-link,.f-crumb{color:#d1d8c6!important}.f-card,.glass-panel{background:var(--f-panel)!important;border:1px solid var(--f-line)!important;box-shadow:none!important;border-radius:14px!important}.glass-input,.f-fields input,.f-fields select,.f-label select{background:#191e17!important;border:1px solid #56624c!important;color:#f5f1e7!important;border-radius:8px!important}.glass-input:focus{border-color:#d5e6ae!important;box-shadow:0 0 0 3px #d5e6ae22!important}.f-primary,.workspace-section button.bg-emerald-600{background:#d5e6ae!important;color:#1b2919!important;border:1px solid #d5e6ae!important}.f-secondary{background:#323b2c!important;color:#f3f1e6!important;border-color:#536049!important}.f-primary:hover{background:#e6f0cc!important}.f-secondary:hover{background:#414e38!important}.workspace-section h2,.workspace-section h3{letter-spacing:.015em!important}.workspace-section label{font-size:11px!important}.workspace-section .glass-panel{padding:clamp(16px,2vw,24px)}.workspace-section .font-mono{font-variant-numeric:tabular-nums}.f-hero{border-radius:14px!important;background:#293929!important}.f-stat{background:#1b2119!important}.f-option{background:#252c21!important}.f-note{background:#283829!important}.f-fields label,.f-label{color:#d5dccb!important}.f-scroll th{background:#303a2b!important;color:#e5eadb!important}#rs-plot{background:#1b2119!important}.living-lung{display:none!important}.siri-orb:before,.siri-orb:after{display:none!important}.siri-orb{border-radius:12px!important;background:#d5e6ae!important;color:#263820!important}.siri-orb:before{content:'L';display:grid!important;place-items:center;inset:0;animation:none;border:0;font:600 25px Georgia,serif}.siri-orb{box-shadow:none!important}.siri-overlay,#lyra-ultimate-panel{background:#111710dd!important}#lyra-ultimate-card,#al-mechanics,#an-lab,#icu-lab{background:#20271e!important;border-color:#526448!important}#lyra-ultimate-launcher{background:#d5e6ae!important;color:#263820!important;border-radius:10px!important}.lyra-ultimate-msg.bot{background:#2d3628!important;color:#f4f0e5!important}.lyra-ultimate-msg.user{background:#40543a!important;color:#f3f6e9!important}.lyra-u-btn{background:#303e2b!important;border-color:#607153!important;color:#f5f1e7!important}.lyra-provider-row{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:0 0 12px;font-size:12px;color:#dce4d2}.lyra-provider-row select{padding:6px 10px}.lyra-provider-row span{font-size:10px;color:#b7c1ae}.f-mark{background:#d5e6ae!important;color:#263820!important}canvas{max-width:100%} @media(max-width:720px){.f-content{padding:16px 12px 72px}.f-intro{padding:20px!important;min-height:0}.f-intro h1{font-size:34px!important}.f-sidebar{background:#20271e!important}.lyra-provider-row span{flex-basis:100%}}\n</style>{% endraw %}"+"</body>",1)

DASHBOARD_HTML=DASHBOARD_HTML.replace("</body>", '{% raw %}<style>\n#section-dashboard .resp-toolbar{display:grid;grid-template-columns:1.2fr 1fr 1fr;gap:14px;margin-bottom:18px;align-items:stretch}\n#section-dashboard .resp-toolbar>.glass-panel{min-width:0;min-height:142px;display:flex;flex-direction:column;align-items:stretch;justify-content:space-between;gap:12px;padding:18px!important}\n#section-dashboard .resp-toolbar>.glass-panel:nth-child(2){flex-direction:row;align-items:center}\n#section-dashboard .resp-toolbar .siri-orb{width:46px!important;height:46px!important;flex:none;border:0}\n#section-dashboard .resp-toolbar .siri-orb:before{font-size:22px}\n#section-dashboard .resp-toolbar>.glass-panel:nth-child(2)>div{display:flex;gap:12px;align-items:center;min-width:0}\n#section-dashboard .resp-toolbar select{width:100%;padding:10px!important;margin-top:8px;font-size:13px}\n#section-dashboard .resp-toolbar h2,#section-dashboard .resp-simulation h3{font-size:12px!important;font-weight:650;color:#c7d6b7!important;margin:0 0 9px}\n#section-dashboard .resp-toolbar button:not(.siri-orb),#calc-form button[type=submit]{border:1px solid #667755!important;box-shadow:none!important;border-radius:8px!important;padding:10px 13px!important;font-size:12px!important;font-weight:650;letter-spacing:0!important;text-transform:none!important;background:#35452e!important;color:#f4f0e5!important}\n#calc-form button[type=submit]{width:100%;margin-top:8px;background:#d5e6ae!important;color:#263820!important;border-color:#d5e6ae!important;min-height:44px}\n#section-dashboard .resp-simulation{display:grid;grid-template-columns:minmax(290px,1fr) minmax(0,1.7fr);gap:18px;align-items:start}\n#section-dashboard .resp-simulation>div{min-width:0;grid-column:auto!important}\n#section-dashboard .resp-simulation>div:nth-child(2){display:grid;gap:14px}\n#section-dashboard .resp-simulation>div:nth-child(2)>.glass-panel:first-child{border-left:4px solid #a4b98d!important;background:#2e3a29!important}\n#section-dashboard #ai-cond{font-family:Georgia,serif;font-weight:400;font-size:29px;line-height:1.2;margin:7px 0 8px}\n#section-dashboard #ai-desc{font-size:13px;line-height:1.65;color:#e0e5d9}\n#calc-form{display:grid;gap:13px}\n#calc-form>.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}\n#calc-form>.grid.grid-cols-2{grid-template-columns:repeat(2,minmax(0,1fr))}\n#calc-form>.grid>div{min-width:0}\n#calc-form input:not([type=hidden]){box-sizing:border-box;width:100%;min-height:36px;padding:8px;font-size:13px}\n#calc-form label{display:block;margin:0 0 5px;line-height:1.2;color:#bec6b6}\n#section-dashboard .resp-metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}\n#section-dashboard .resp-metrics>.glass-panel{padding:15px!important;text-align:left;min-width:0;min-height:78px;background:#22291f!important}\n#section-dashboard .resp-metrics>.glass-panel>span{display:block;font-size:11px;color:#c6d1bc}\n#section-dashboard .resp-metrics>.glass-panel>div{margin-top:5px;font-size:22px;font-weight:650;color:#d5e6ae}\n#section-dashboard .resp-metrics>.glass-panel>div span.text-xs{font-size:10px;color:#c6d1bc}\n#section-dashboard .resp-simulation ul{display:grid;gap:7px;list-style:none;padding:0;margin:0}\n#section-dashboard .resp-simulation li{display:flex;gap:8px;padding:10px 12px;border-radius:8px;background:#1d231b;font-size:12px;line-height:1.6;color:#d9dfd2;border:1px solid #3c4836}\n@media(min-width:1500px){#section-dashboard .resp-metrics{grid-template-columns:repeat(4,minmax(0,1fr))}}\n@media(max-width:1150px){#section-dashboard .resp-toolbar{grid-template-columns:repeat(2,minmax(0,1fr))}#section-dashboard .resp-toolbar>.glass-panel:last-child{grid-column:1/-1;min-height:100px}#section-dashboard .resp-simulation{grid-template-columns:minmax(0,1fr)}}\n@media(max-width:620px){#section-dashboard .resp-toolbar{grid-template-columns:minmax(0,1fr)}#section-dashboard .resp-toolbar>.glass-panel{min-height:108px}#section-dashboard .resp-toolbar>.glass-panel:last-child{grid-column:auto}#section-dashboard .resp-simulation{gap:12px}}\n</style>{% endraw %}'+"</body>",1)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
