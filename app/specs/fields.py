"""Spec fields kept per catalog version: label, unit, kind and plausible range (values outside are dropped)."""

# name: (label in Portuguese, unit, kind, min, max, model_level)
# model_level = the same for every trim of a model (body dimensions), so a sheet that does not name trims still fills it.
FIELDS = {
    "length_mm": ("Comprimento", "mm", "num", 2800, 6200, True),
    "width_mm": ("Largura", "mm", "num", 1400, 2300, True),
    "height_mm": ("Altura", "mm", "num", 1300, 2200, True),
    "wheelbase_mm": ("Entre-eixos", "mm", "num", 1900, 3800, True),
    "ground_clearance_mm": ("Vão livre do solo", "mm", "num", 90, 350, False),
    "trunk_l": ("Porta-malas", "L", "num", 80, 2500, True),
    "cargo_l": ("Volume da caçamba", "L", "num", 300, 2500, True),
    "curb_weight_kg": ("Peso em ordem de marcha", "kg", "num", 650, 3800, False),
    "tank_l": ("Tanque", "L", "num", 20, 160, True),
    "seats": ("Lugares", "", "int", 2, 9, True),
    "hp": ("Potência", "cv", "num", 40, 1300, False),
    "torque_nm": ("Torque", "N·m", "num", 50, 1600, False),
    "accel_0_100_s": ("0 a 100 km/h", "s", "num", 2, 25, False),
    "top_speed_kmh": ("Velocidade máxima", "km/h", "num", 100, 350, False),
    "battery_kwh": ("Bateria", "kWh", "num", 5, 200, False),
    "screen_in": ("Tela da multimídia", "pol.", "num", 4, 30, False),
    "cluster_in": ("Painel de instrumentos digital", "pol.", "num", 3, 30, False),
    "wireless_mirroring": ("Espelhamento sem fio (Android Auto / Apple CarPlay)", "", "bool", None, None, False),
    "wired_mirroring": ("Espelhamento com cabo", "", "bool", None, None, False),
    "wireless_charger": ("Carregador de celular por indução", "", "bool", None, None, False),
    "connected": ("Conectividade / Wi-Fi a bordo", "", "bool", None, None, False),
    "rear_camera": ("Câmera de ré", "", "bool", None, None, False),
    "cam360": ("Câmera 360°", "", "bool", None, None, False),
    "airbags": ("Airbags", "", "int", 0, 12, False),
    "aeb": ("Frenagem autônoma de emergência", "", "bool", None, None, False),
    "adaptive_cruise": ("Piloto automático adaptativo", "", "bool", None, None, False),
    "lane_keep": ("Assistente de permanência em faixa", "", "bool", None, None, False),
    "blind_spot": ("Alerta de ponto cego", "", "bool", None, None, False),
}
NUMERIC = [k for k, v in FIELDS.items() if v[2] in ("num", "int")]
BOOLEAN = [k for k, v in FIELDS.items() if v[2] == "bool"]
