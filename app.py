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
        hashed_pw = generate_password_hash('admin2026')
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

BACKGROUND_SVG = """
<svg class="living-lung" viewBox="0 0 500 500" xmlns="http://www.w3.org/2000/svg">
    <defs>
        <radialGradient id="cyanGrad" cx="50%" cy="50%" r="60%">
            <stop offset="0%" stop-color="#22d3ee" stop-opacity="0.6"/>
            <stop offset="50%" stop-color="#0891b2" stop-opacity="0.8"/>
            <stop offset="100%" stop-color="#164e63" stop-opacity="1"/>
        </radialGradient>
        <filter id="glow"><feGaussianBlur stdDeviation="6" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
    </defs>
    <g filter="url(#glow)">
        <path d="M245 40 h10 v80 h-10 z" fill="#06b6d4"/>
        <path d="M250 120 L190 160 L195 170 L250 135 L305 170 L310 160 Z" fill="#06b6d4"/>
        <path d="M230 135 C 130 90, 50 210, 70 330 C 90 390, 190 390, 230 330 C 250 270, 240 180, 230 135 Z" fill="url(#cyanGrad)"/>
        <path d="M270 135 C 370 90, 450 210, 430 330 C 410 390, 310 390, 270 330 C 250 270, 260 180, 270 135 Z" fill="url(#cyanGrad)"/>
    </g>
</svg>
"""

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
            settings: "Settings", logout: "Logout", db_title: "Pathology Matrix",
            select_preset: "-- Select Pathology --", override: "Manual Override",
            btn_scan: "Synchronize Data", standby_title: "System Standby", standby_desc: "Select pathology, scan patient record, or activate Lyra.",
            primary_diag: "Primary Diagnosis", physio: "Physiology", action_plan: "Action Plan",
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
            <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
                <!-- Pathology Preset Selector -->
                <div class="glass-panel p-6 rounded-3xl flex flex-col justify-between">
                    <div>
                        <h2 class="text-xs font-bold text-cyan-400 uppercase tracking-widest mb-3" data-i18n="db_title">Pathology Matrix</h2>
                        <select id="preset-dropdown" onchange="loadPreset(this.value)" class="w-full glass-input px-4 py-3 rounded-xl text-sm font-semibold">
                            <option value="custom" data-i18n="select_preset">-- Select Pathology --</option>
                            {% for key in DISEASE_PROFILES.keys() %}
                            <option value="{{ key }}" {% if result.preset_id == key %}selected{% endif %}>{{ DISEASE_PROFILES[key].condition }}</option>
                            {% endfor %}
                        </select>
                    </div>
                    <button onclick="document.getElementById('notes-modal').classList.remove('hidden')" class="w-full mt-4 py-3 rounded-xl bg-cyan-600 hover:bg-cyan-500 transition font-bold text-white text-xs uppercase tracking-wider shadow-lg glow-cyan" data-i18n="btn_scan">Synchronize Data</button>
                </div>
                <!-- Minimal Lyra / Siri-like Assistant -->
                <div class="glass-panel p-5 rounded-3xl flex items-center justify-between gap-4">
                    <div class="flex items-center gap-4 min-w-0">
                        <button onclick="openLyraHub()" class="siri-orb !w-14 !h-14 shrink-0" aria-label="Open Lyra"></button>
                        <div class="min-w-0"><div class="text-xs font-black text-white">Lyra</div><p id="lyra-status" class="text-[11px] text-slate-400 truncate">Ready when you are</p></div>
                    </div>
                    <button id="lyra-btn" onclick="toggleLyra()" class="px-4 py-2.5 rounded-2xl bg-violet-500/10 border border-violet-400/20 text-violet-200 text-[10px] font-black uppercase tracking-widest">Ask</button>
                </div>

                <!-- Export & Config Copy -->
                <div class="glass-panel p-6 rounded-3xl flex flex-col justify-between">
                    <div>
                        <h2 class="text-xs font-bold text-emerald-400 uppercase tracking-widest mb-1">Configuration Telemetry</h2>
                        <p class="text-xs text-slate-300 font-mono">Active Model Sync ID: <span class="text-white font-bold uppercase">{{ result.preset_id }}</span></p>
                    </div>
                    <button id="copy-btn" onclick="copyConfiguration()" class="w-full py-3 rounded-xl bg-slate-800 hover:bg-slate-700 border border-white/10 transition font-bold text-white text-xs uppercase tracking-wider" data-i18n="copy_btn">Copy Config</button>
                </div>
            </div>

            <!-- SIMULATION FORM & DIAGNOSTIC CORE -->
            <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <!-- Ventilator Parameters Input Form -->
                <div class="lg:col-span-4 glass-panel p-6 rounded-3xl">
                    <h3 class="text-xs font-bold text-slate-400 uppercase tracking-widest mb-4" data-i18n="override">Manual Override</h3>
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
                        <button type="submit" class="w-full py-3.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 transition font-bold text-white uppercase text-xs tracking-widest mt-2 shadow-lg glow-cyan">Compute Telemetry</button>
                    </form>
                </div>

                <!-- Diagnostic Breakdown & Metrics -->
                <div class="lg:col-span-8 space-y-6">
                    <!-- AI Diagnosis Banner -->
                    <div class="glass-panel p-6 rounded-3xl border-l-4 border-cyan-400">
                        <span class="text-[10px] font-bold text-cyan-400 uppercase tracking-widest" data-i18n="primary_diag">Primary Diagnosis</span>
                        <h2 id="ai-cond" class="text-2xl font-black text-white mt-1 mb-2">{{ result.ai_condition }}</h2>
                        <p id="ai-desc" class="text-sm text-slate-300 leading-relaxed">{{ result.ai_description }}</p>
                    </div>

                    <!-- Metrics Grid -->
                    <div class="grid grid-cols-2 md:grid-cols-4 gap-4">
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
                <p class="text-xs text-slate-300 leading-relaxed">All synchronized presets adhere strictly to institutional mechanical ventilation guidelines, ARDSNet low tidal volume scaling, and physiologic acid-base balancing equations. Verify ventilator alarms and inspect patient circuit integrity continuously.</p>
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
      #nexus3-hero,#nexus3-mission,#operator-deck,#advanced-command-center{display:none!important}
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
            <p class="text-xs text-slate-300">Paste physician notes, patient presentation narratives, or EHR triage data below to automatically map pathology and calculate parameters:</p>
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
        return redirect(url_for("dashboard"))
    return render_template_string(LOGIN_HTML)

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
        return redirect(url_for("dashboard"))
    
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
        return redirect(url_for("dashboard"))
        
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
function renderNexusHistory(){const q=(document.getElementById('nx-search')?.value||'').toLowerCase(),body=document.getElementById('nx-history-body'),rows=nexusHistory.filter(x=>(x.condition+' '+x.acid_base_status).toLowerCase().includes(q));body.innerHTML=rows.length?rows.map(x=>`<tr class="border-b border-white/5 hover:bg-white/[0.03]"><td class="py-3 text-slate-500">${new Date(x.created_at).toLocaleString()}</td><td class="text-white">${x.condition||x.preset_id}</td><td>${nexusNum(x.compliance).toFixed(1)}</td><td>${nexusNum(x.pao2).toFixed(1)}</td><td>${nexusNum(x.paco2).toFixed(1)}</td><td>${x.fio2?(nexusNum(x.pao2)/(nexusNum(x.fio2)/100)).toFixed(0):'—'}</td><td>${nexusNum(x.shunt).toFixed(1)}%</td><td>${nexusNum(x.ph).toFixed(2)}</td></tr>`).join(''):'<tr><td colspan="8" class="py-8 text-center text-slate-500">No matching records.</td></tr>';}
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
    if any(x in q for x in ("help", "commands", "what can you do", "capabilities")):
        return ("LYRA CORE • LOCAL MODE\nI can explain current simulator values; teach respiratory mechanics; "
                "explain compliance, resistance, PEEP, plateau and driving pressure; discuss oxygenation, "
                "ventilation, ABGs, asthma, COPD and ARDS; and help with basic simulator commands. "
                "Try: ‘Explain my current values’, ‘What is compliance?’, ‘Explain PEEP’, ‘What is the P/F ratio?’, or ‘Explain respiratory acidosis’. "
                "Open-ended questions can use the optional OpenAI connection when its key, billing and quota are available.")
    if any(x in q for x in ("explain my current", "current values", "my values", "explain values", "interpret values", "simulator values", "summarize values")):
        return _lyra_local_explanation(safe_context)

    if any(x in q for x in ("lung anatomy lab", "alveolar micro", "lung lobes", "3d lung")):
        intro = ("LUNG ANATOMY LAB • EDUCATIONAL MODEL\nThe anatomical right lung has three lobes; the left has two. The trachea divides into main bronchi, then lobar and smaller airways. Alveoli are the principal sites of gas exchange. The lab animates schematic geometry using the passive mechanics model, not measured human anatomy. ")
        explanations = {"asthma": "Asthma increases airway resistance through variable airflow obstruction; the micro-view depicts narrowing with retained septa.", "emphysema": "Emphysema destroys alveolar walls and reduces elastic recoil; the micro-view depicts enlarged airspaces.", "ards": "ARDS involves inflammatory injury, edema and heterogeneous aeration; the simplified model represents reduced compliance, not shunt or recruitment.", "fibrosis": "Pulmonary fibrosis involves interstitial scarring and reduced compliance; the micro-view depicts thickened septa."}
        return intro + next((v for k, v in explanations.items() if k in q), "Rotate the model to inspect the airway tree and lobes, and compare phenotype presets or import Mechanics Lab settings. The illustration is not diagnostic.")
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
            "For broader open-ended questions, configure OPENAI_API_KEY in Render; if the API is unavailable, I will keep using local explanations.")


@app.route("/api/lyra/status")
def lyra_api_status():
    if not _login_required():
        return {"error": "authentication_required"}, 401
    key = os.environ.get("OPENAI_API_KEY") or os.environ.get("LYRA_API_KEY")
    return {"ok": True, "ai_enabled": bool(key), "model": LYRA_MODEL,
            "provider": "OpenAI Responses API", "endpoint_configured": bool(LYRA_ENDPOINT)}


@app.route("/api/lyra/chat", methods=["POST"])
def lyra_api_chat():
    if not _login_required():
        return {"error": "authentication_required"}, 401
    data = request.get_json(silent=True) or {}
    message = str(data.get("message") or "").strip()
    if not message:
        return {"error": "empty_message"}, 400
    if len(message) > 4000:
        return {"error": "message_too_long"}, 413
    context = data.get("context") if isinstance(data.get("context"), dict) else {}
    metrics = context.get("metrics") if isinstance(context.get("metrics"), dict) else {}
    allowed = {"vt", "rr", "pip", "pplat", "peep", "fio2", "pao2", "paco2", "ph", "compliance", "resistance", "shunt", "vd_vt", "minute_vent"}
    safe_metrics = {k: v for k, v in metrics.items() if k in allowed and isinstance(v, (int, float)) and math.isfinite(v)}
    safe_context = {"preset": str(context.get("preset") or "not selected")[:80], "metrics": safe_metrics}
    key = os.environ.get("OPENAI_API_KEY") or os.environ.get("LYRA_API_KEY")
    if not key:
        return {"ok": True, "mode": "local", "reply": _lyra_local_reply(message, safe_context)}

    history = data.get("history") if isinstance(data.get("history"), list) else []
    turns = []
    for item in history[-8:]:
        if isinstance(item, dict) and item.get("role") in ("user", "assistant") and isinstance(item.get("content"), str):
            turns.append({"role": item["role"], "content": item["content"][:1200]})
    prompt = ("You are Lyra, a clear and careful educational respiratory-medicine assistant for medical students. "
              "Explain physiology accurately and step by step. This is an educational simulator, not a validated medical device. "
              "Never diagnose a real patient or issue patient-specific treatment orders. For emergencies advise immediate local emergency/clinical help. "
              "Do not ask for or repeat identifiable patient information. Distinguish facts from uncertainty. Context: " +
              json.dumps(safe_context, ensure_ascii=False))
    body = json.dumps({"model": LYRA_MODEL, "instructions": prompt,
                       "input": turns + [{"role": "user", "content": message}],
                       "max_output_tokens": 900}).encode("utf-8")
    req = urllib.request.Request(LYRA_ENDPOINT, data=body,
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))
        reply = result.get("output_text", "")
        if not reply:
            reply = "\n".join(c.get("text", "") for o in result.get("output", [])
                              for c in o.get("content", []) if c.get("type") == "output_text")
        if not reply:
            raise ValueError("empty AI response")
        _audit("LYRA_AI_CHAT", "model=" + LYRA_MODEL)
        return {"ok": True, "mode": "ai", "model": LYRA_MODEL, "reply": reply}
    except urllib.error.HTTPError as exc:
        provider_message = ""
        provider_code = ""
        try:
            err_payload = json.loads(exc.read().decode("utf-8", "replace"))
            err_obj = err_payload.get("error", {}) if isinstance(err_payload, dict) else {}
            provider_message = str(err_obj.get("message", ""))[:350]
            provider_code = str(err_obj.get("code", ""))[:80]
        except Exception:
            pass
        app.logger.warning("Lyra provider HTTP error status=%s code=%s message=%s", exc.code, provider_code, provider_message)
        # Keep Lyra usable for every prompt even when OpenAI rejects the request.
        if exc.code == 401:
            detail = "OpenAI rejected the API key; using local Lyra Core. Check OPENAI_API_KEY in Render."
        elif exc.code == 429:
            detail = "OpenAI quota or rate limit is unavailable; using local Lyra Core. Check API billing and usage."
        elif exc.code == 400:
            detail = "OpenAI rejected the request; using local Lyra Core. Check the configured model and Render logs."
        else:
            detail = f"OpenAI returned HTTP {exc.code}; using local Lyra Core."
        return {"ok": True, "mode": "local_fallback", "reply": _lyra_local_reply(message, safe_context),
                "notice": detail}
    except (urllib.error.URLError, TimeoutError) as exc:
        app.logger.warning("Lyra connection failed: %s", type(exc).__name__)
        return {"ok": True, "mode": "local_fallback", "reply": _lyra_local_reply(message, safe_context),
                "notice": "AI connection unavailable; Lyra Core answered locally."}
    except (ValueError, json.JSONDecodeError) as exc:
        app.logger.warning("Lyra response parsing failed: %s", type(exc).__name__)
        return {"ok": True, "mode": "local_fallback", "reply": _lyra_local_reply(message, safe_context),
                "notice": "The AI response could not be read; Lyra Core answered locally."}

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
<footer class="p-4 border-t border-white/10"><div class="flex gap-2"><button id="lyra-ultimate-mic" class="lyra-u-btn" onclick="lyraUltimateListenToggle()">🎙</button><input id="lyra-ultimate-input" class="glass-input rounded-xl px-4 py-3 text-sm flex-1 min-w-0" placeholder="Talk to Lyra or type a question…" onkeydown="if(event.key==='Enter')lyraUltimateSend()"><button class="lyra-u-btn" onclick="lyraUltimateSend()">SEND</button></div><div class="text-[9px] text-slate-500 mt-2 text-center">Educational support only, not diagnosis or real-time patient management. Do not enter identifiable patient information. AI mode sends messages to your configured AI provider.</div></footer>
</div></div>
<script>
(function(){
 const panel=document.getElementById('lyra-ultimate-panel'),feed=document.getElementById('lyra-ultimate-messages'),status=document.getElementById('lyra-ultimate-status'),orb=document.getElementById('lyra-ultimate-orb');let listening=false,rec=null,wakePending=false,voiceOut=true,history=[];
 const lang=()=>({en:'en-US',es:'es-ES',fr:'fr-FR'}[localStorage.getItem('selectedLang')||'en']||'en-US');
 async function checkLyraStatus(){try{const r=await fetch('/api/lyra/status',{headers:{'X-Requested-With':'XMLHttpRequest'}});if(!r.ok)throw new Error('status unavailable');const d=await r.json();state(d.ai_enabled?'OpenAI key configured • quota checked on request':'Local Core ready • OpenAI optional',false)}catch(e){state('Local Core ready • status check unavailable',false)}}
 function bubble(t,who){const d=document.createElement('div');d.className='lyra-ultimate-msg '+who;d.textContent=t;feed.appendChild(d);feed.scrollTop=feed.scrollHeight;}
 function speak(t){if(voiceOut&&window.speechSynthesis){speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(t);u.lang=lang();u.rate=.97;speechSynthesis.speak(u)}}
 function state(t,on){status.textContent=t;orb.classList.toggle('active',!!on)}
 function getContext(){const n=id=>{const e=document.getElementById(id);const raw=e?.value??e?.innerText;const v=parseFloat(String(raw??'').replace(/[^0-9.+-]/g,''));return Number.isFinite(v)?v:null};const vt=n('vt_input'),rr=n('rr');return {preset:document.getElementById('current_preset_id')?.value||document.getElementById('preset_id')?.value||'not selected',metrics:{vt,rr,pip:n('pip'),pplat:n('pplat')??n('val-pplat'),peep:n('peep'),fio2:n('fio2'),pao2:n('val-pao2'),paco2:n('val-paco2'),ph:n('val-ph'),compliance:n('val-compliance'),resistance:n('val-resistance'),shunt:n('val-shunt'),vd_vt:n('val-dead'),minute_vent:(vt!==null&&rr!==null)?Math.round(vt*rr/1000*100)/100:null}}}
 function commandLike(t){return /^(load |open |show |go to |switch to |compare |set |new case|surprise me|give me a case|analyze |voice on|voice off|stop|sleep|cinema|save note)/i.test(t)}
 async function send(t){t=(t||'').trim();if(!t)return;bubble(t,'user');history.push({role:'user',content:t});state('Thinking…',true);
  if(/^(open|show|launch) (the )?(lung anatomy|anatomy|3d lung|lung) lab$/i.test(t)){window.lyraUltimateClose();window.aeroOpenAnatomy();const reply='Lung Anatomy Lab opened.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return;}
  if(/^(open|show|launch) (the )?(mechanics|respiratory mechanics|waveform) lab$/i.test(t)){window.lyraUltimateClose();window.aeroOpenMechanics();const reply='Mechanics Lab opened.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return;}
  if(commandLike(t)&&typeof processLyraCommand==='function'){try{processLyraCommand(t,localStorage.getItem('selectedLang')||'en');const reply=document.getElementById('lyra-status')?.innerText||'Command processed.';bubble(reply,'bot');history.push({role:'assistant',content:reply});speak(reply);state('Command complete',false);return}catch(e){}}
  try{const r=await fetch('/api/lyra/chat',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'XMLHttpRequest'},body:JSON.stringify({message:t,context:getContext(),history:history.slice(-8)})});const d=await r.json();if(!r.ok)throw Error(d.message||'Lyra could not respond.');const reply=d.reply||'No response.';bubble(reply,'bot');history.push({role:'assistant',content:reply});history=history.slice(-16);speak(reply);state(d.mode==='ai'?'AI connected • '+(d.model||'ready'):(d.notice||'Local mode • AI optional'),false)}catch(e){bubble(e.message||'Connection error.','bot');state('Connection issue',false)}}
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
# NEXUS LAB 02 — Interactive schematic 3D lung anatomy
# ==========================================
ANATOMY_LAB_UI = r"""{% raw %}
<style>
#an-lab{width:min(1320px,96vw);max-height:94vh;max-height:94dvh;margin:auto;padding:0;overflow:auto;background:#081321;color:#e2e8f0;border:1px solid #345069;border-radius:22px;font:14px/1.5 system-ui,sans-serif;color-scheme:dark}#an-lab::backdrop{background:#020617dd;backdrop-filter:blur(7px)}#an-lab *{box-sizing:border-box}#an-lab h2,#an-lab h3{margin:0;color:#f1f5f9}#an-lab h2{font-size:23px}#an-lab small{color:#a1b3c9}#an-lab button,#an-lab select{background:#15263a;border:1px solid #3a566e;color:#e2e8f0;border-radius:9px;padding:8px 12px;font:inherit;cursor:pointer}#an-lab button:hover{border-color:#67e8f9}#an-lab button:focus-visible,#an-lab input:focus-visible,#an-lab select:focus-visible{outline:2px solid #67e8f9;outline-offset:2px}.an-head,.an-tools{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:16px 20px;border-bottom:1px solid #203449}.an-tools{justify-content:flex-start;padding:12px 20px}.an-grid{display:grid;grid-template-columns:minmax(210px,270px) minmax(0,1fr);gap:14px;padding:16px 20px}.an-card{background:#101e2e;border:1px solid #263d54;border-radius:13px;padding:14px;min-width:0}.an-side{display:flex;flex-direction:column;gap:14px}.an-control label{display:flex;justify-content:space-between;gap:5px;color:#d6e6f5;font-size:12px}.an-control input[type=range],.an-control select{width:100%;accent-color:#67e8f9}.an-control output{color:#67e8f9;font-weight:700}.an-main{display:grid;gap:12px;min-width:0}.an-visual{position:relative;background:radial-gradient(ellipse at center,#16314b,#070f1b 75%);border-radius:12px;overflow:hidden}.an-visual canvas{display:block;width:100%;height:auto;aspect-ratio:760/520;touch-action:pan-y}.an-overlay{position:absolute;top:12px;left:12px;pointer-events:none;font-size:12px;color:#9cecf8}.an-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.an-kpi{padding:10px;border-radius:10px;background:#122439;border:1px solid #29425a}.an-kpi b{display:block;color:#9cecf8;font-size:21px;font-variant-numeric:tabular-nums}.an-kpi small{display:block;font-size:11px}.an-bottom{display:grid;grid-template-columns:1fr 1fr;gap:12px}.an-bottom svg{width:100%;height:auto}.an-note{white-space:pre-line;color:#c6d7e8;font-size:13px;line-height:1.6}.an-check{display:flex;gap:8px;align-items:center}.an-check input{accent-color:#67e8f9}.an-eyebrow{font-size:10px;letter-spacing:.21em;color:#67e8f9;font-weight:800}.an-primary{border-color:#32788b!important;color:#9cecf8!important}#an-lab .an-legend{display:flex;flex-wrap:wrap;gap:12px;font-size:11px;color:#a1b3c9}@media(max-width:780px){ .an-grid{grid-template-columns:1fr;padding:10px}.an-kpis{grid-template-columns:1fr 1fr}.an-bottom{grid-template-columns:1fr}.an-head,.an-tools{padding:12px}}
</style>
<dialog id="an-lab" aria-labelledby="an-title">
<header class="an-head"><div><div class="an-eyebrow">AEROLUNG / NEXUS LAB 02</div><h2 id="an-title">Interactive Lung Anatomy Laboratory</h2><small>Interactive 3D anatomical illustration · Passive mechanics model · Education only</small></div><button type="button" id="an-close">Close ×</button></header>
<div class="an-tools"><button type="button" id="an-play" class="an-primary">Pause breathing</button><button type="button" id="an-front">Anterior</button><button type="button" id="an-back">Posterior</button><button type="button" id="an-import">Import Mechanics Lab</button><button type="button" id="an-mechanics">Open Mechanics Lab</button><button type="button" id="an-ask">Ask Lyra about this model</button><small id="an-status" role="status">Independent anatomy sandbox</small></div>
<div class="an-grid"><aside class="an-side an-card"><h3>Model controls</h3>
<div class="an-control"><label for="an-preset">Illustrative phenotype</label><select id="an-preset"><option value="normal">Normal</option><option value="asthma">Asthma / bronchospasm</option><option value="emphysema">Emphysema</option><option value="ards">ARDS / edema</option><option value="fibrosis">Fibrosis</option><option value="custom">Custom / imported</option></select></div>
<div class="an-control"><label for="an-mode">Ventilation mode</label><select id="an-mode"><option value="pc">Pressure control</option><option value="vc">Volume control</option></select></div>
<div class="an-control" id="an-pc-row"><label for="an-pc">Pressure above PEEP <output id="an-pc-v"></output></label><input id="an-pc" type="range" min="2" max="35" step="0.5" value="10"></div>
<div class="an-control" id="an-vt-row" hidden><label for="an-vt">Tidal volume <output id="an-vt-v"></output></label><input id="an-vt" type="range" min="150" max="900" step="10" value="500"></div>
<div class="an-control"><label for="an-c">Compliance <output id="an-c-v"></output></label><input id="an-c" type="range" min="10" max="120" step="1" value="55"></div>
<div class="an-control"><label for="an-r">Resistance <output id="an-r-v"></output></label><input id="an-r" type="range" min="2" max="60" step="1" value="6"></div>
<div class="an-control"><label for="an-rr">Breathing rate <output id="an-rr-v"></output></label><input id="an-rr" type="range" min="5" max="40" step="1" value="14"></div>
<div class="an-control"><label for="an-ie">I:E (1 : x) <output id="an-ie-v"></output></label><input id="an-ie" type="range" min="0.5" max="6" step="0.1" value="2"></div>
<div class="an-control"><label for="an-peep">External PEEP <output id="an-peep-v"></output></label><input id="an-peep" type="range" min="0" max="20" step="1" value="5"></div>
<div class="an-control" id="an-hold-row" hidden><label for="an-hold">Inspiratory hold <output id="an-hold-v"></output></label><input id="an-hold" type="range" min="0" max="35" step="5" value="15"></div>
<div class="an-control"><label for="an-yaw">Rotation <output id="an-yaw-v">0°</output></label><input id="an-yaw" type="range" min="-180" max="180" step="1" value="0"></div>
<div class="an-control"><label for="an-zoom">Zoom <output id="an-zoom-v">100%</output></label><input id="an-zoom" type="range" min="75" max="150" step="5" value="100"></div>
<label class="an-check"><input id="an-airways" type="checkbox"> Show internal airway tree</label><label class="an-check"><input id="an-labels" type="checkbox" checked> Show anatomy labels</label><label class="an-check"><input id="an-surface" type="checkbox" checked> Show lung surface</label>
<small>Presets are illustrative teaching examples, not clinical thresholds or treatment settings. Geometry exaggerates motion for visibility.</small></aside>
<main class="an-main"><div class="an-kpis"><div class="an-kpi"><small>Delivered VT</small><b id="an-k-vt">—</b><small>mL / breath</small></div><div class="an-kpi"><small>Relative volume</small><b id="an-k-vol">—</b><small>mL above PEEP equilibrium</small></div><div class="an-kpi"><small>Intrinsic PEEP</small><b id="an-k-auto">—</b><small>cmH₂O · model</small></div><div class="an-kpi"><small>Time constant</small><b id="an-k-tau">—</b><small>seconds</small></div></div>
<div class="an-card"><div class="an-visual"><canvas id="an-canvas" width="760" height="520" aria-label="Rotating schematic three dimensional lungs and airway tree"></canvas><div class="an-overlay"><b id="an-phase">INSPIRATION</b><br><span id="an-flow">Flow —</span></div></div><div class="an-legend"><span>Rose: lung tissue · grooves: lobar fissures</span><span style="color:#e9c9ab">Ivory: airway tree</span><span>Drag horizontally or use rotation slider</span></div></div>
<div class="an-bottom"><section class="an-card"><h3>Alveolar micro-view</h3><small>Conceptual structure; not a histology image</small><svg id="an-alveoli" viewBox="0 0 340 210" role="img" aria-label="Schematic alveolar cluster and disease features"></svg><p class="an-note" id="an-micro-note"></p></section><section class="an-card"><h3>Physiology &amp; anatomy</h3><p class="an-note" id="an-interpret"></p><h3>Volume through the breath</h3><svg id="an-trace" viewBox="0 0 340 100" role="img" aria-label="Relative lung volume trace"></svg><small>Animation follows the same passive single-compartment mathematical model as Mechanics Lab. It does not simulate regional recruitment, gas exchange, or real anatomical deformation.</small></section></div></main></div></dialog>
<script>
(function(){'use strict';
const $=id=>document.getElementById('an-'+id),dlg=$('lab'),canvas=$('canvas'),ctx=canvas.getContext('2d');
const keys=['vt','pc','c','r','rr','ie','peep','hold'],units={vt:' mL',pc:' cmH₂O',c:' mL/cmH₂O',r:' cmH₂O/L/s',rr:' /min',ie:'',peep:' cmH₂O',hold:'%'};
const cases={normal:{p:[500,10,55,6,14,2,5,15],rgb:[210,120,142],air:1,desc:'Normal illustration: five lobes (three anatomical right, two anatomical left), branching conducting airways and elastic alveolar units.',micro:'Thin alveolar septa and a relatively open conducting airway.'},asthma:{p:[500,14,60,35,16,3,5,15],rgb:[193,119,166],air:.58,desc:'Asthma: bronchoconstriction and airway inflammation increase airflow resistance. Prolonged emptying may produce air trapping; the alveolar structure is not typically destroyed.',micro:'Narrowed small airway shown schematically; alveolar septa are retained.'},emphysema:{p:[500,10,95,25,14,3,5,15],rgb:[187,149,172],air:.78,desc:'Emphysema: loss of alveolar walls and elastic recoil can increase compliance and contribute to expiratory flow limitation. Residual volume can remain elevated.',micro:'Larger merged airspaces illustrate loss of alveolar septa; not a quantitative measurement.'},ards:{p:[400,18,20,9,22,2,8,15],rgb:[146,104,164],air:1,desc:'ARDS: inflammatory injury, edema and heterogeneous loss of aeration reduce respiratory-system compliance. The model illustrates stiffness only; it does not compute shunt or recruitment.',micro:'Blue shading depicts edema and heterogeneous aeration conceptually.'},fibrosis:{p:[400,18,24,7,22,2,5,15],rgb:[155,145,159],air:1,desc:'Fibrosis: interstitial scarring can make lungs less compliant. A given pressure change delivers less volume in this pressure-control illustration.',micro:'Thickened septal outlines illustrate interstitial fibrosis.'},custom:{rgb:[207,133,155],air:1,desc:'Custom mechanics: geometry uses generic lung anatomy. Compliance and resistance alone cannot identify a disease.',micro:'Generic alveolar schematic; no disease inferred.'}};
let model=null,frame=0,playing=!window.matchMedia('(prefers-reduced-motion: reduce)').matches,origin=0,elapsed=0,drag=null,lastUI=0;
function params(){return Object.fromEntries([['mode',$('mode').value],...keys.map(k=>[k,Number($(k).value)])]);}
function write(k,n){const e=$(k);e.value=Math.max(Number(e.min),Math.min(Number(e.max),n));}
function pathSVG(tag,attrs){const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;}
function micro(){const type=$('preset').value,s=cases[type],svg=$('alveoli');svg.replaceChildren();const airway=type==='asthma'?9:22;svg.append(pathSVG('path',{d:'M 20 105 L 117 105 M 117 105 L 158 65 M 117 105 L 158 145',stroke:'#7dd3e5','stroke-width':airway,fill:'none','stroke-linecap':'round'}));const nodes=type==='emphysema'?[[207,62,47],[267,122,51],[189,153,43]]:[[185,55,29],[239,48,26],[271,91,29],[246,146,30],[191,155,28],[164,108,24],[219,103,24]];nodes.forEach(([x,y,r],i)=>{svg.append(pathSVG('circle',{cx:x,cy:y,r,fill:type==='ards'&&i%2===0?'#386a94':'#9e5877','fill-opacity':.55,stroke:type==='fibrosis'?'#e0c7a9':'#ffc1cc','stroke-width':type==='fibrosis'?6:2}));});const cap=pathSVG('path',{d:'M 163 22 C 307 4 334 154 269 184 C 211 210 143 177 140 130',stroke:'#fb7185','stroke-width':3,fill:'none','stroke-dasharray':'6 3'});svg.append(cap);$('micro-note').textContent=s.micro;}
function drawTrace(){const svg=$('trace');svg.replaceChildren();const max=Math.max(1,...model.points.map(d=>d.v));const X=t=>8+324*t/model.T,Y=v=>88-78*v/max;svg.append(pathSVG('line',{x1:8,x2:332,y1:88,y2:88,stroke:'#405970'}),pathSVG('polyline',{points:model.points.map(d=>`${X(d.t)},${Y(d.v)}`).join(' '),stroke:'#67e8f9','stroke-width':2,fill:'none'}),pathSVG('line',{id:'an-marker',x1:8,x2:8,y1:8,y2:88,stroke:'#fff','stroke-dasharray':'3 3'}));}
function refresh(){const p=params();model=window.aeroComputeMechanics(p);keys.forEach(k=>{$(k+'-v').textContent=(k==='ie'?p[k].toFixed(1):p[k])+units[k]});$('pc-row').hidden=p.mode!=='pc';$('vt-row').hidden=p.mode!=='vc';$('hold-row').hidden=p.mode!=='vc';$('k-vt').textContent=model.vt.toFixed(0);$('k-auto').textContent=model.auto.toFixed(2);$('k-tau').textContent=model.tau.toFixed(2);$('interpret').textContent=cases[$('preset').value].desc+'\n\nTime constant = R × C. Expiration lasts '+model.teTau.toFixed(1)+' time constants. '+(model.teTau<3?'Incomplete emptying is prominent in this passive model.':'Passive emptying is more complete in this model.')+'\n'+(p.mode==='pc'?'Pressure control: delivered VT varies with C, R and inspiratory time.':'Volume control: delivered VT is set; the pressure required varies with C and R.');micro();drawTrace();elapsed=0;origin=performance.now();render(0);}
// Continuous procedural organ surfaces, not independent ellipsoid lobes.
// Profile: normalized height, medial edge, lateral edge, anterior/posterior depth.
const profile=[[0,.95,1.22,.08,.08],[.025,.38,1.83,.49,.60],[.075,.22,2.05,.69,.79],[.23,.20,2.16,.79,.84],[.43,.22,2.10,.77,.80],[.60,.30,1.96,.67,.73],[.75,.39,1.75,.54,.63],[.88,.48,1.49,.40,.46],[.96,.59,1.21,.26,.29],[.99,.77,1.02,.11,.13],[1,.90,.90,0,0]];
function prof(h,k){let i=0;while(i<profile.length-2&&h>profile[i+1][0])i++;const p=profile[i],q=profile[i+1],a=profile[Math.max(0,i-1)],b=profile[Math.min(profile.length-1,i+2)],d=q[0]-p[0],t=(h-p[0])/d,m0=(q[k]-a[k])/(q[0]-a[0]),m1=(b[k]-p[k])/(b[0]-p[0]);return (2*t*t*t-3*t*t+1)*p[k]+(t*t*t-2*t*t+t)*d*m0+(-2*t*t*t+3*t*t)*q[k]+(t*t*t-t*t)*d*m1;}
function lung(h,a,side){h=Math.max(0,Math.min(1,h));const ca=Math.cos(a),sa=Math.sin(a),inner=prof(h,1),outer=prof(h,2),med=Math.pow(Math.max(0,-ca),2),front=Math.max(0,sa),notch=side===1?.49*Math.exp(-Math.pow((h-.39)/.18,2))*med*(.38+.62*front):0;let x=(inner+outer)/2+(outer-inner)/2*ca+notch;const z=(sa>=0?prof(h,3):prof(h,4))*sa;const y=-1.82+3.92*h+.16*Math.exp(-h*18)*Math.max(0,-ca)+.055*Math.exp(-h*25)*sa;return [side*x*(side===1?.96:1),y-(side===-1?.035:0),z+.13*med*front];}
const positions=[],normals=[],coords=[],triangles=[];const H=64,A=88;
function vertex(h,a,s){let p=lung(h,a,s),u=lung(Math.min(.99999,h+.0003),a,s).map((v,i)=>v-lung(Math.max(.00001,h-.0003),a,s)[i]),v=lung(h,a+.001,s).map((v,i)=>v-lung(h,a-.001,s)[i]),n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],m=Math.hypot(...n)||1;n=n.map(x=>x/m*s);return {p,n,h,a,s};}
for(const s of [-1,1])for(let i=0;i<H;i++)for(let j=0;j<A;j++){const h0=.0001+.9998*i/H,h1=.0001+.9998*(i+1)/H,a0=2*Math.PI*j/A,a1=2*Math.PI*(j+1)/A;const vs=[vertex(h0,a0,s),vertex(h1,a0,s),vertex(h1,a1,s),vertex(h0,a1,s)];for(const idx of [[0,1,2],[0,2,3]]){const t=idx.map(k=>vs[k]);triangles.push(t);t.forEach(v=>{positions.push(...v.p);normals.push(...v.n);coords.push(v.h,v.a,v.s);});}}
// GPU shading, depth testing, smoothly interpolated normals. CPU fallback for older browsers.
const gpu=document.createElement('canvas');gpu.width=canvas.width*2;gpu.height=canvas.height*2;
let gl=null,program=null,loc=null;try{gl=gpu.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false,preserveDrawingBuffer:true});if(!gl)throw Error('WebGL unavailable');
const vs=`attribute vec3 p,n,uv;uniform float angle,scale,zoom;varying vec3 N,V,U,P;void main(){float c=cos(angle),s=sin(angle);vec3 q=p*vec3(scale,1.+(scale-1.)*.60,scale);vec3 r=vec3(q.x*c+q.z*s,q.y,-q.x*s+q.z*c);vec3 nn=normalize(n/vec3(scale,1.+(scale-1.)*.60,scale));N=vec3(nn.x*c+nn.z*s,nn.y,-nn.x*s+nn.z*c);V=r;U=uv;P=p;float w=7.-r.z;gl_Position=vec4(r.x*7.*95.*zoom/380.,r.y*7.*95.*zoom/260.-.035*w,-r.z*.25,w);}`;
const fs=`precision mediump float;varying vec3 N,V,U,P;uniform vec3 tint;uniform float disease;float hash(vec3 p){return fract(sin(dot(p,vec3(12.9898,78.233,37.719)))*43758.5453);}void main(){vec3 n=normalize(N);vec3 L=normalize(vec3(-.55,.72,1.));vec3 view=normalize(vec3(0.,0.,7.)-V);float lam=max(0.,dot(n,L));float rim=pow(1.-max(0.,dot(n,view)),2.7);float spec=pow(max(0.,dot(n,normalize(L+view))),34.);float h=U.x,a=U.y;float oblique=.50-.20*sin(a);float f=exp(-pow((h-oblique)/.0065,2.));float horizontal=exp(-pow((h-.57+.035*cos(a))/.0055,2.))*smoothstep(-.1,.28,sin(a));if(U.z<0.)f=max(f,horizontal);float fine=hash(floor(P*90.));float mottling=sin(P.x*17.+sin(P.y*12.))*sin(P.z*20.+P.y*16.);vec3 col=tint*(.70+.32*lam+.07*mottling+.055*(fine-.5));col=mix(col,vec3(.35,.095,.14),f*.63);col+=vec3(.20,.13,.11)*spec*.55;col+=vec3(.06,.065,.085)*rim;if(disease>2.5&&disease<3.5)col=mix(col,vec3(.38,.23,.30),smoothstep(.1,.85,mottling)*.38);gl_FragColor=vec4(col,1.);}`;
function shader(type,source){const sh=gl.createShader(type);gl.shaderSource(sh,source);gl.compileShader(sh);if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));return sh;}
program=gl.createProgram();gl.attachShader(program,shader(gl.VERTEX_SHADER,vs));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,fs));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));gl.useProgram(program);for(const [name,data] of [['p',positions],['n',normals],['uv',coords]]){const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(data),gl.STATIC_DRAW);const l=gl.getAttribLocation(program,name);gl.enableVertexAttribArray(l);gl.vertexAttribPointer(l,3,gl.FLOAT,false,0,0);}loc=Object.fromEntries(['angle','scale','zoom','tint','disease'].map(k=>[k,gl.getUniformLocation(program,k)]));gl.enable(gl.DEPTH_TEST);gl.clearColor(0,0,0,0);}catch(e){console.warn('Anatomy GPU fallback',e.message);gl=null;}
const branches=[[[0,2.48,0],[0,.72,0],.142],[[0,.72,0],[-.80,.23,.02],.112],[[0,.72,0],[.80,.23,.02],.104]];
for(const s of [-1,1]){const root=[s*.80,.23,.02];for(const [x,y,z,w] of [[1.13,1.30,.02,.070],[1.56,.30,.42,.057],[1.27,-1.22,-.20,.081]]){if(s===1&&y===.30)continue;const end=[s*x,y,z];branches.push([root,end,w]);for(const d of [-1,1]){const tip=[s*(x+.20),y+d*.25,z+d*.16];branches.push([end,tip,w*.52]);for(const e of [-1,1]){const t=[tip[0]+s*.12,tip[1]+e*.17,tip[2]+e*.12];branches.push([tip,t,w*.26]);branches.push([t,[t[0]+s*.06,t[1]+e*.12,t[2]-.06],w*.13]);}}}}
function render(t){if(!model||!ctx)return;const point=model.points.find(d=>d.t>=t)||model.points[0],v=point.v,scale=1+Math.min(.21,Math.max(0,v)/3500),type=$('preset').value,base=cases[type],angle=Number($('yaw').value)*Math.PI/180,zoom=Number($('zoom').value)/100,cos=Math.cos(angle),sin=Math.sin(angle),unit=95*zoom;
function rot(p,expand=true){const x=p[0]*(expand?scale:1),y=p[1]*(expand?1+(scale-1)*.60:1),z=p[2]*(expand?scale:1);return [x*cos+z*sin,y,-x*sin+z*cos];}
function project(p){const perspective=7/(7-p[2]);return [380+p[0]*unit*perspective,269-p[1]*unit*perspective];}
function segment(a,b,color,w){const A=project(rot(a)),B=project(rot(b));ctx.beginPath();ctx.moveTo(...A);ctx.lineTo(...B);ctx.lineWidth=w;ctx.strokeStyle=color;ctx.lineCap='round';ctx.stroke();}
ctx.clearRect(0,0,760,520);const bg=ctx.createRadialGradient(380,255,40,380,255,420);bg.addColorStop(0,'#1b3344');bg.addColorStop(.65,'#0c1b29');bg.addColorStop(1,'#07111c');ctx.fillStyle=bg;ctx.fillRect(0,0,760,520);
// Subtle floor and silhouette depth, no grid across the organ.
const shadow=ctx.createRadialGradient(380,466,15,380,466,230);shadow.addColorStop(0,'#02060cb0');shadow.addColorStop(1,'#02060c00');ctx.save();ctx.translate(0,466);ctx.scale(1,.16);ctx.translate(0,-466);ctx.fillStyle=shadow;ctx.fillRect(130,220,500,500);ctx.restore();
// Draw main bronchial bifurcation behind the lung surface, so the hila connect naturally.
for(const [a,b,w] of branches.slice(1,3)){segment(a,b,'#60443d',w*unit*2.1);segment(a,b,'#ad8977',w*unit*1.8);segment(a,b,'#e5c2a6',w*unit*.87);}
if($('surface').checked){const tint=({normal:[.84,.45,.48],asthma:[.81,.40,.44],emphysema:[.82,.56,.49],ards:[.66,.34,.40],fibrosis:[.73,.56,.53],custom:[.84,.45,.48]})[type];if(gl&&!gl.isContextLost()){gl.viewport(0,0,gpu.width,gpu.height);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.uniform1f(loc.angle,angle);gl.uniform1f(loc.scale,scale);gl.uniform1f(loc.zoom,zoom);gl.uniform3fv(loc.tint,tint);gl.uniform1f(loc.disease,type==='ards'?3:0);gl.drawArrays(gl.TRIANGLES,0,positions.length/3);ctx.drawImage(gpu,0,0,760,520);}else{const faces=triangles.map(f=>{const p=f.map(v=>rot(v.p)),n=f.reduce((a,v)=>a.map((x,i)=>x+v.n[i]/3),[0,0,0]),nr=rot(n,false);return {p,n:nr,z:p.reduce((s,v)=>s+v[2],0)/3,h:f[0].h,a:f[0].a,s:f[0].s};}).filter(f=>f.n[2]>.01).sort((a,b)=>a.z-b.z);for(const f of faces){let light=.53+.46*Math.max(0,-.43*f.n[0]+.52*f.n[1]+.73*f.n[2]);const color='rgb('+tint.map(x=>Math.round(Math.min(255,x*255*light))).join(',')+')';ctx.beginPath();f.p.forEach((p,i)=>{const q=project(p);i?ctx.lineTo(...q):ctx.moveTo(...q);});ctx.closePath();ctx.fillStyle=color;ctx.strokeStyle=color;ctx.lineWidth=1.3;ctx.fill();ctx.stroke();}
// Draw continuous smooth fissure paths instead of stair-stepped mesh bands.
for(const side of [-1,1])for(const kind of ['oblique','horizontal']){if(side===1&&kind==='horizontal')continue;let previous=null;ctx.beginPath();for(let j=0;j<=240;j++){const a=2*Math.PI*j/240,h=kind==='oblique'?.50-.20*Math.sin(a):.57-.035*Math.cos(a),v=vertex(h,a,side),n=rot(v.n,false),p=rot(v.p);const visible=n[2]>.14&&(kind==='oblique'||Math.sin(a)>-.10);if(!visible){previous=null;continue;}const q=project(p);if(previous)ctx.lineTo(...q);else ctx.moveTo(...q);previous=q;}ctx.strokeStyle='#6b303fbb';ctx.lineWidth=2.1*zoom;ctx.lineJoin='round';ctx.lineCap='round';ctx.stroke();}
}}
// Trachea and main bronchi; optional internal airway overlay.
const showInternal=$('airways').checked;for(let i=0;i<branches.length;i++){if(i>0&&!showInternal&&$('surface').checked)continue;const [a,b,w]=branches[i],width=Math.max(1,w*unit*1.85*(i===0?1:base.air));const opacity=i===0||!$('surface').checked?1:.74;ctx.save();ctx.globalAlpha=opacity;segment(a,b,'#664a44',width+2);segment(a,b,'#a68776',width);segment(a,b,'#e9c9ab',width*.53);ctx.restore();}
// Cartilaginous rings of trachea.
for(let j=0;j<11;j++){const y=.79+j*.157,pts=[];for(let k=0;k<=18;k++){const a=2*Math.PI*k/18;pts.push([.139*Math.cos(a),y,.139*Math.sin(a)]);}ctx.beginPath();pts.forEach((p,i)=>{const q=project(rot(p));i?ctx.lineTo(...q):ctx.moveTo(...q);});ctx.strokeStyle='#f2d8bf90';ctx.lineWidth=1.5*zoom;ctx.stroke();}
// Orientation labels and restrained leader lines.
if($('labels').checked){ctx.font='600 11px system-ui';ctx.fillStyle='#b9cbd9';ctx.textAlign='center';ctx.fillText('TRACHEA',445,36);ctx.beginPath();ctx.moveTo(414,33);ctx.lineTo(393,33);ctx.strokeStyle='#8fa6b580';ctx.lineWidth=1;ctx.stroke();for(const [side,label] of [[-1,'RIGHT LUNG · 3 LOBES'],[1,'LEFT LUNG · 2 LOBES']]){const q=project(rot([side*1.25,0,0]));const x=q[0]<380?117:643,y=410+(side===1?18:0);ctx.beginPath();ctx.moveTo(x,y-8);ctx.lineTo(q[0],q[1]+68);ctx.strokeStyle='#8fa6b56b';ctx.lineWidth=1;ctx.stroke();ctx.fillText(label,x,y);}ctx.fillStyle='#829aab';ctx.fillText(Math.abs(Number($('yaw').value))<45?'ANTERIOR VIEW':Math.abs(Number($('yaw').value))>135?'POSTERIOR VIEW':'OBLIQUE VIEW',380,501);}
const now=performance.now();if(now-lastUI>75||!playing||t===0){lastUI=now;$('phase').textContent=point.phase==='inspire'?'INSPIRATION':point.phase==='hold'?'INSPIRATORY HOLD':'EXPIRATION';$('flow').textContent='Flow '+point.f.toFixed(1)+' L/min';$('k-vol').textContent=v.toFixed(0);const mark=$('marker');if(mark){mark.setAttribute('x1',8+324*t/model.T);mark.setAttribute('x2',8+324*t/model.T);}}}
function tick(now){if(!dlg.open||!playing){frame=0;return;}elapsed=((now-origin)/1000)%model.T;render(elapsed);frame=requestAnimationFrame(tick);}
function play(){cancelAnimationFrame(frame);frame=0;$('play').textContent=playing?'Pause breathing':'Resume breathing';if(playing&&dlg.open){origin=performance.now()-elapsed*1000;frame=requestAnimationFrame(tick);}else render(elapsed);}
function load(){const s=cases[$('preset').value];if(s.p){keys.forEach((k,i)=>write(k,s.p[i]));$('mode').value='pc';}$('status').textContent='Illustrative phenotype · independent settings';refresh();}
window.aeroOpenAnatomy=()=>{if(!dlg.open){dlg.showModal();refresh();play();}};
$('close').onclick=()=>dlg.close();dlg.addEventListener('close',()=>{cancelAnimationFrame(frame);frame=0;drag=null;});$('play').onclick=()=>{playing=!playing;play();};$('preset').onchange=load;$('mode').onchange=refresh;keys.forEach(k=>$(k).addEventListener('input',()=>{refresh();$('status').textContent='Mechanics adjusted · phenotype illustration retained';}));
function view(){ $('yaw-v').textContent=$('yaw').value+'°';$('zoom-v').textContent=$('zoom').value+'%';render(elapsed);}
['yaw','zoom','airways','labels','surface'].forEach(k=>$(k).addEventListener('input',view));$('front').onclick=()=>{$('yaw').value=0;view();};$('back').onclick=()=>{$('yaw').value=180;view();};
canvas.addEventListener('pointerdown',e=>{if(e.pointerType==='touch')return;drag={x:e.clientX,yaw:Number($('yaw').value)};canvas.setPointerCapture(e.pointerId);});canvas.addEventListener('pointermove',e=>{if(!drag)return;let a=drag.yaw+(e.clientX-drag.x)*.65;$('yaw').value=((a+180)%360+360)%360-180;view();});['pointerup','pointercancel','lostpointercapture'].forEach(t=>canvas.addEventListener(t,()=>{drag=null;}));
$('import').onclick=()=>{const p=window.aeroMechanicsParams();keys.forEach(k=>write(k,p[k]));$('mode').value=p.mode;$('preset').value='custom';refresh();$('status').textContent='Copied current Mechanics Lab settings · independent copy';};$('mechanics').onclick=()=>{dlg.close();window.aeroOpenMechanics();};$('ask').onclick=()=>{const type=$('preset').value,q=type==='custom'?'Explain the lung anatomy laboratory':'Explain lung anatomy laboratory '+type;dlg.close();window.lyraUltimateOpen();window.lyraUltimateQuick(q);};
})();
</script>
{% endraw %}"""
DASHBOARD_HTML = DASHBOARD_HTML.replace('</body>', ANATOMY_LAB_UI + '\n</body>')
DASHBOARD_HTML = DASHBOARD_HTML.replace('    <!-- MAIN CONTENT AREA -->', '    <div class="px-6 pt-2"><button type="button" onclick="aeroOpenAnatomy()" class="px-3 py-2 rounded-xl text-xs font-bold text-pink-200 bg-pink-900/30 border border-pink-400/30">◉ Lung Anatomy Lab</button> <span class="text-xs text-slate-400 ml-2">Rotatable 3D schematic, breathing &amp; alveoli</span></div>\n    <!-- MAIN CONTENT AREA -->', 1)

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

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
