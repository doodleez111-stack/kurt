import time
import threading
import mss
import numpy as np
import ctypes
import pyautogui 
from PyQt5.QtWidgets import (
    QWidget, 
    QVBoxLayout, 
    QHBoxLayout, 
    QGroupBox, 
    QLabel, 
    QComboBox, 
    QLineEdit, 
    QSpinBox, 
    QCheckBox, 
    QPushButton, 
    QGridLayout, 
    QFrame
)
from PyQt5.QtCore import QThread, pyqtSignal, Qt, QTimer

from drivers import driver, SCAN_CODES, TR_UPPER_MAP, SC_R
from snipper import Snipper

# --- TUŞ KODLARI ---
VK_CAPITAL = 0x14
VK_X = 0x58
VK_V = 0x56
VK_OEM_102 = 0xE2
SC_F1 = 0x3B
SC_F2 = 0x3C
SC_F3 = 0x3D
SC_W  = 0x11

class RogueWorker(QThread):
    state_signal = pyqtSignal(bool) 
    mode_signal = pyqtSignal(bool)

    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.running = True
        self.active = False       
        self.is_attacking = False 
        self.pk_mode = False
        self.x_pressed_prev = False
        
        self.styx_requested = False 
        self.shield_requested = False
        
        self.last_lf = 0
        self.last_wolf = 0
        self.last_def_time = 0
        self.def_turn = 1
        self.current_bar = SC_F1 

    def reset_buffs(self):
        self.last_lf = 0
        self.last_wolf = 0
        self.last_def_time = 0
        self.def_turn = 1
        self.current_bar = None

    def safe_move(self, x, y):
        driver.mouse_move(int(x), int(y))
    
    def safe_click_r(self, x, y):
        driver.sag_tikla(int(x), int(y))

    def press_key_safe(self, key_name, duration=0.05):
        if not key_name: return
        code = SCAN_CODES.get(key_name.lower())
        if code:
            driver.tus_basili_tut(code)
            time.sleep(duration)
            driver.tus_birak(code)

    def switch_bar(self, bar_text):
        target = SC_F1
        if bar_text == "F2": target = SC_F2
        elif bar_text == "F3": target = SC_F3
        driver.tus_bas(target); self.current_bar = target; time.sleep(0.05)

    # --- BUFF KONTROLÜ ---
    def check_and_cast_buffs(self):
        """ 
        Buffları kontrol eder ve basar.
        Eğer basarsa True döner.
        """
        if not self.active: return False
        now = time.time()

        # 1. LIGHT FEET (En Acil)
        if self.ui.chk_lf.isChecked() and (now - self.last_lf > self.ui.spin_lf_time.value()):
            self.press_key_safe(self.ui.txt_lf.text())
            self.last_lf = now; time.sleep(0.1); return True 

        # 2. DEFANS
        if self.ui.chk_def_loop.isChecked():
            wait = self.ui.spin_def1_time.value() if self.def_turn == 1 else self.ui.spin_def2_time.value()
            if now - self.last_def_time > wait:
                k = self.ui.txt_def1.text() if self.def_turn == 1 else self.ui.txt_def2.text()
                p = self.ui.combo_def1_page.currentText() if self.def_turn == 1 else self.ui.combo_def2_page.currentText()
                self.switch_bar(p); self.press_key_safe(k, 0.1)
                self.last_def_time = now; self.def_turn = 2 if self.def_turn == 1 else 1
                time.sleep(0.2); self.switch_bar("F1"); return True 

        # 3. WOLF
        if self.ui.chk_wolf.isChecked():
            if (now - self.last_wolf > self.ui.spin_wolf_time.value()):
                p = self.ui.combo_wolf_page.currentText()
                self.switch_bar(p); self.press_key_safe(self.ui.txt_wolf.text(), 0.1)
                self.last_wolf = now; time.sleep(0.5); self.switch_bar("F1"); return True

        return False

    # --- ACTIVE SLEEP (UYURKEN ÇALIŞAN FONKSİYON) ---
    def smart_sleep(self, duration):
        """
        Belirtilen süre kadar bekler AMA:
        1. F11 kapandıysa durur.
        2. Tuşlara (V, <) basılırsa durur.
        3. BUFF ZAMANI GELDİYSE durur ve buff basar.
        """
        start = time.time()
        while time.time() - start < duration:
            # F11 Kontrolü
            if not self.active: return True 

            # Tuşlar
            if ctypes.windll.user32.GetAsyncKeyState(VK_V) & 0x8000:
                if not self.v_pressed_prev: self.styx_requested = True; self.v_pressed_prev = True; return True
            else: self.v_pressed_prev = False

            if ctypes.windll.user32.GetAsyncKeyState(VK_OEM_102) & 0x8000:
                if not self.shield_pressed_prev: self.shield_requested = True; self.shield_pressed_prev = True; return True
            else: self.shield_pressed_prev = False

            if ctypes.windll.user32.GetAsyncKeyState(VK_X) & 0x8000:
                if not self.x_pressed_prev:
                    self.pk_mode = not self.pk_mode; self.mode_signal.emit(self.pk_mode); self.x_pressed_prev = True; return True
            else: self.x_pressed_prev = False

            # *** BUFF KONTROLÜ (UYKU İÇİNDE) ***
            if self.check_and_cast_buffs():
                return True # Buff basıldı, uykuyu böl ve başa dön

            time.sleep(0.01) # 10ms hassasiyet
        return False

    def perform_shield_swap(self):
        try:
            c_shield = self.ui.shield_coord
            if not c_shield: return
            old_x, old_y = pyautogui.position()
            self.safe_move(c_shield[0], c_shield[1]); time.sleep(0.05)
            self.safe_click_r(c_shield[0], c_shield[1]); time.sleep(0.05)
            self.safe_move(old_x, old_y)
        except: pass
        finally: self.shield_requested = False

    def perform_styx_combo(self):
        try:
            c_a = self.ui.styx_coords.get('point_a'); c_b = self.ui.styx_coords.get('point_b'); c_c = self.ui.styx_coords.get('point_c')
            key_skill = self.ui.txt_styx_skill.text().lower()
            page = self.ui.combo_styx_page.currentText()
            swap_delay = self.ui.spin_styx_speed.value() / 1000.0
            if not c_a or not c_b or not c_c: return

            self.switch_bar(page); time.sleep(0.1)
            self.safe_move(c_a[0], c_a[1]); time.sleep(0.05); self.safe_click_r(c_a[0], c_a[1]); time.sleep(swap_delay)
            self.safe_move(c_b[0], c_b[1]); time.sleep(0.05); self.safe_click_r(c_b[0], c_b[1]); time.sleep(swap_delay + 0.15)
            self.press_key_safe(key_skill, 0.15); time.sleep(0.6) 
            self.safe_move(c_b[0], c_b[1]); time.sleep(0.05); self.safe_click_r(c_b[0], c_b[1]); time.sleep(swap_delay)
            self.safe_move(c_c[0], c_c[1]); time.sleep(0.05); self.safe_click_r(c_c[0], c_c[1]); time.sleep(swap_delay)
            self.switch_bar("F1")
        except: pass
        finally: self.styx_requested = False 

    def check_hp_color(self):
        if not self.ui.hp_rect: return "unknown"
        try:
            with mss.mss() as sct:
                rect = self.ui.hp_rect
                check_x = int(rect['x'] + (rect['w'] * 0.8)); check_y = int(rect['y'] + (rect['h'] / 2))
                mon = {'top': check_y - 1, 'left': check_x - 1, 'width': 3, 'height': 3}
                img = np.array(sct.grab(mon)); mean = np.mean(img, axis=(0, 1)); b, g, r = mean[0], mean[1], mean[2]
                if r > 100 and b > 100 and g < 60: return "purple" 
                pct = self.ui.spin_smart_pct.value()
                check_x_min = int(rect['x'] + (rect['w'] * (pct / 100.0)))
                mon_min = {'top': check_y - 1, 'left': check_x_min - 1, 'width': 3, 'height': 3}
                img_min = np.array(sct.grab(mon_min)); r_min = np.mean(img_min, axis=(0, 1))[2]
                if r_min < 90: return "low" 
                return "normal"
        except: return "unknown"

    def run(self):
        while self.running:
            # 1. Tetikleyiciler (F11 Açıkken)
            if self.active:
                if self.styx_requested: self.perform_styx_combo(); continue 
                if self.shield_requested: self.perform_shield_swap(); continue

            # 2. Mod Değişimi
            if ctypes.windll.user32.GetAsyncKeyState(VK_X) & 0x8000:
                if not self.x_pressed_prev:
                    self.pk_mode = not self.pk_mode; self.mode_signal.emit(self.pk_mode); self.x_pressed_prev = True
            else: self.x_pressed_prev = False
            
            # 3. ANA KİLİT
            if not self.active: 
                self.current_bar = None
                # Dururken de tuşları dinle
                self.smart_sleep(0.1); continue

            # 4. Acil Durumlar
            hp_status = self.check_hp_color()
            if self.ui.chk_cure.isChecked() and hp_status == "purple":
                k = self.ui.txt_cure.text().lower(); p = self.ui.combo_cure_page.currentText()
                self.switch_bar(p); self.press_key_safe(k, 0.1); time.sleep(0.1)
                self.press_key_safe(k, 0.1); time.sleep(0.1); self.switch_bar("F1"); continue 

            if self.ui.chk_smart.isChecked() and hp_status == "low": self.spam_minor_once()
            if self.ui.chk_caps.isChecked() and (ctypes.windll.user32.GetAsyncKeyState(VK_CAPITAL) & 0x8000):
                self.spam_minor_once(); time.sleep(self.ui.spin_caps_speed.value() / 1000.0)

            # 5. BUFF KONTROLÜ (Döngü Başı)
            if self.check_and_cast_buffs(): continue 

            # 6. Atak
            if not self.is_attacking: 
                self.smart_sleep(0.01); continue

            try:
                driver.tus_bas(SCAN_CODES['z']); delay = self.ui.spin_speed.value() / 1000.0
                bars = []
                if self.ui.chk_f1.isChecked(): bars.append({'key': SC_F1, 'name': 'F1', 'skills': self.ui.txt_f1.text()})
                if self.ui.chk_f2.isChecked(): bars.append({'key': SC_F2, 'name': 'F2', 'skills': self.ui.txt_f2.text()})
                if self.ui.chk_f3.isChecked(): bars.append({'key': SC_F3, 'name': 'F3', 'skills': self.ui.txt_f3.text()})

                if not bars: self.smart_sleep(0.1); continue

                for bar in bars:
                    if not self.active or not self.is_attacking or self.styx_requested or self.shield_requested: break 
                    
                    self.switch_bar(bar['name'])
                    
                    for k in bar['skills']:
                        if not self.active or not self.is_attacking: break
                        if self.styx_requested or self.shield_requested: break 
                        
                        # --- ARA KONTROL (HER SKILL ÖNCESİ) ---
                        # Eğer Buff basıldıysa veya tuşa basıldıysa döngüyü kır
                        if self.check_and_cast_buffs(): break 
                        
                        if self.pk_mode:
                            if self.ui.chk_minor.isChecked(): self.spam_minor_once()
                            driver.tus_bas(SC_R); self.press_key_safe(k)
                            driver.tus_bas(SC_W); driver.tus_bas(SC_R)
                            
                            # Smart Sleep ile bekle (Tuş gelirse uyanır)
                            if self.smart_sleep(delay): break 
                            
                            if self.ui.chk_minor.isChecked(): self.spam_minor_once()
                        else:
                            self.press_key_safe(k); driver.tus_bas(SC_W); driver.tus_bas(SC_R)
                            if self.smart_sleep(delay): break
            except: self.smart_sleep(0.1)

    def spam_minor_once(self):
        keys = self.ui.txt_minor.text()
        for m in keys:
            mc = TR_UPPER_MAP.get(m, m.lower())
            if mc in SCAN_CODES: driver.tus_bas(SCAN_CODES[mc])

class AttackTab(QWidget):
    global_state_signal = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.hp_rect = None; self.sn = None      
        l = QVBoxLayout(); l.setSpacing(5); l.setContentsMargins(5, 5, 5, 5)
        self.styx_coords = {'point_a': None, 'point_b': None, 'point_c': None}; self.shield_coord = None; self.temp_btn = None

        g_top = QGroupBox("Genel Ayarlar"); h_top = QHBoxLayout(g_top); h_top.setContentsMargins(2,5,2,2)
        self.lbl_mode_status = QPushButton("FARM"); self.lbl_mode_status.setFixedHeight(30); self.lbl_mode_status.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold; border:none;")
        h_top.addWidget(self.lbl_mode_status)
        h_top.addWidget(QLabel("Hız:")); self.spin_speed = QSpinBox(); self.spin_speed.setRange(50, 5000); self.spin_speed.setValue(350); self.spin_speed.setFixedWidth(60); h_top.addWidget(self.spin_speed)
        l.addWidget(g_top)

        g_skill = QGroupBox("Skill Bar Düzeni"); v_sk = QVBoxLayout(g_skill); v_sk.setSpacing(2); v_sk.setContentsMargins(2,5,2,2)
        h_f1 = QHBoxLayout(); self.chk_f1=QCheckBox("F1 Aktif"); self.chk_f1.setChecked(True); h_f1.addWidget(self.chk_f1); h_f1.addStretch(); self.txt_f1=QLineEdit("12345"); self.txt_f1.setFixedWidth(150); h_f1.addWidget(self.txt_f1); v_sk.addLayout(h_f1)
        h_f2 = QHBoxLayout(); self.chk_f2=QCheckBox("F2 Aktif"); h_f2.addWidget(self.chk_f2); h_f2.addStretch(); self.txt_f2=QLineEdit("123"); self.txt_f2.setFixedWidth(150); h_f2.addWidget(self.txt_f2); v_sk.addLayout(h_f2)
        h_f3 = QHBoxLayout(); self.chk_f3=QCheckBox("F3 Aktif"); h_f3.addWidget(self.chk_f3); h_f3.addStretch(); self.txt_f3=QLineEdit("123"); self.txt_f3.setFixedWidth(150); h_f3.addWidget(self.txt_f3); v_sk.addLayout(h_f3)
        l.addWidget(g_skill)

        g_rogue = QGroupBox("Rogue Özel Ayarları"); grid = QGridLayout(g_rogue); grid.setSpacing(5); grid.setContentsMargins(5, 10, 5, 5)
        grid.addWidget(QLabel("Özellik"),0,0); grid.addWidget(QLabel("Sayfa"),0,1); grid.addWidget(QLabel("Tuş"),0,2); grid.addWidget(QLabel("Süre/Ayar"),0,3)
        self.chk_minor=QCheckBox("Kombo Mn"); self.chk_minor.setChecked(True); grid.addWidget(self.chk_minor,1,0); grid.addWidget(QLabel("-"),1,1); self.txt_minor=QLineEdit("78"); self.txt_minor.setFixedWidth(30); grid.addWidget(self.txt_minor,1,2); grid.addWidget(QLabel("(PK Mod)"),1,3)
        self.chk_caps=QCheckBox("Caps Mn"); grid.addWidget(self.chk_caps,2,0); grid.addWidget(QLabel("-"),2,1); grid.addWidget(QLabel("-"),2,2); self.spin_caps_speed=QSpinBox(); self.spin_caps_speed.setValue(50); self.spin_caps_speed.setFixedWidth(50); self.spin_caps_speed.setSuffix("ms"); grid.addWidget(self.spin_caps_speed,2,3)
        self.chk_smart=QCheckBox("Akıllı Mn"); grid.addWidget(self.chk_smart,3,0); grid.addWidget(QLabel("-"),3,1); self.btn_hp_sel=QPushButton("HP"); self.btn_hp_sel.setFixedWidth(30); self.btn_hp_sel.clicked.connect(self.sel_hp); grid.addWidget(self.btn_hp_sel,3,2); self.spin_smart_pct=QSpinBox(); self.spin_smart_pct.setValue(90); self.spin_smart_pct.setFixedWidth(50); self.spin_smart_pct.setSuffix("%"); grid.addWidget(self.spin_smart_pct,3,3)
        self.chk_lf=QCheckBox("LightFeet"); self.chk_lf.setChecked(True); grid.addWidget(self.chk_lf,4,0); grid.addWidget(QLabel("-"),4,1); self.txt_lf=QLineEdit("9"); self.txt_lf.setFixedWidth(30); grid.addWidget(self.txt_lf,4,2); self.spin_lf_time=QSpinBox(); self.spin_lf_time.setValue(8); self.spin_lf_time.setFixedWidth(50); self.spin_lf_time.setSuffix("s"); grid.addWidget(self.spin_lf_time,4,3)
        self.chk_wolf=QCheckBox("Oto Wolf"); grid.addWidget(self.chk_wolf,5,0); self.combo_wolf_page=QComboBox(); self.combo_wolf_page.addItems(["F1","F2","F3"]); self.combo_wolf_page.setCurrentText("F2"); self.combo_wolf_page.setFixedWidth(45); grid.addWidget(self.combo_wolf_page,5,1); self.txt_wolf=QLineEdit("0"); self.txt_wolf.setFixedWidth(30); grid.addWidget(self.txt_wolf,5,2); self.spin_wolf_time=QSpinBox(); self.spin_wolf_time.setRange(10, 3600); self.spin_wolf_time.setValue(120); self.spin_wolf_time.setFixedWidth(50); self.spin_wolf_time.setSuffix("s"); grid.addWidget(self.spin_wolf_time,5,3)
        self.chk_cure=QCheckBox("Oto Cure"); grid.addWidget(self.chk_cure,6,0); self.combo_cure_page=QComboBox(); self.combo_cure_page.addItems(["F1","F2","F3"]); self.combo_cure_page.setFixedWidth(45); grid.addWidget(self.combo_cure_page,6,1); self.txt_cure=QLineEdit("3"); self.txt_cure.setFixedWidth(30); grid.addWidget(self.txt_cure,6,2); grid.addWidget(QLabel(""),6,3)
        self.chk_def_loop = QCheckBox("Defans Döngüsü"); grid.addWidget(self.chk_def_loop,7,0,1,4)
        h_def = QHBoxLayout(); h_def.setContentsMargins(0,0,0,0); h_def.addWidget(QLabel("1:")); self.combo_def1_page=QComboBox(); self.combo_def1_page.addItems(["F1","F2","F3"]); self.combo_def1_page.setFixedWidth(45); h_def.addWidget(self.combo_def1_page); self.txt_def1=QLineEdit("5"); self.txt_def1.setFixedWidth(20); h_def.addWidget(self.txt_def1); self.spin_def1_time=QSpinBox(); self.spin_def1_time.setValue(15); self.spin_def1_time.setFixedWidth(40); self.spin_def1_time.setSuffix("s"); h_def.addWidget(self.spin_def1_time)
        h_def.addWidget(QLabel("| 2:")); self.combo_def2_page=QComboBox(); self.combo_def2_page.addItems(["F1","F2","F3"]); self.combo_def2_page.setFixedWidth(45); h_def.addWidget(self.combo_def2_page); self.txt_def2=QLineEdit("6"); self.txt_def2.setFixedWidth(20); h_def.addWidget(self.txt_def2); self.spin_def2_time=QSpinBox(); self.spin_def2_time.setValue(30); self.spin_def2_time.setFixedWidth(40); self.spin_def2_time.setSuffix("s"); h_def.addWidget(self.spin_def2_time)
        wid_def = QWidget(); wid_def.setLayout(h_def); grid.addWidget(wid_def,8,0,1,4); l.addWidget(g_rogue)

        g_styx = QGroupBox("Ekstra (V & <)"); v_st = QVBoxLayout(g_styx); v_st.setSpacing(2); v_st.setContentsMargins(2,5,2,2)
        h_sc = QHBoxLayout(); self.btn_a=QPushButton("A(Sol)"); self.btn_a.setFixedWidth(50); self.btn_a.clicked.connect(lambda: self.get_coord('point_a', self.btn_a)); self.btn_b=QPushButton("B(Bow)"); self.btn_b.setFixedWidth(50); self.btn_b.clicked.connect(lambda: self.get_coord('point_b', self.btn_b)); self.btn_c=QPushButton("C(Geri)"); self.btn_c.setFixedWidth(50); self.btn_c.clicked.connect(lambda: self.get_coord('point_c', self.btn_c)); h_sc.addWidget(self.btn_a); h_sc.addWidget(self.btn_b); h_sc.addWidget(self.btn_c); v_st.addLayout(h_sc)
        h_st2 = QHBoxLayout(); h_st2.addWidget(QLabel("Styx:")); self.txt_styx_skill=QLineEdit("2"); self.txt_styx_skill.setFixedWidth(25); h_st2.addWidget(self.txt_styx_skill); h_st2.addWidget(QLabel("Sf:")); self.combo_styx_page=QComboBox(); self.combo_styx_page.addItems(["F1","F2","F3"]); self.combo_styx_page.setCurrentText("F3"); h_st2.addWidget(self.combo_styx_page); h_st2.addWidget(QLabel("Swap:")); self.spin_styx_speed=QSpinBox(); self.spin_styx_speed.setValue(200); self.spin_styx_speed.setFixedWidth(40); h_st2.addWidget(self.spin_styx_speed); v_st.addLayout(h_st2)
        h_shield = QHBoxLayout(); self.btn_shield = QPushButton("Kalkan Yeri Seç"); self.btn_shield.clicked.connect(lambda: self.get_coord_shield(self.btn_shield)); h_shield.addWidget(QLabel("Kalkan (<):")); h_shield.addWidget(self.btn_shield); v_st.addLayout(h_shield); l.addWidget(g_styx)

        self.btn_toggle = QPushButton("BAŞLAT (F11)"); self.btn_toggle.setFixedHeight(35); self.btn_toggle.setStyleSheet("background-color: green; color: white; font-weight: bold;"); self.btn_toggle.clicked.connect(self.toggle_attack_state); l.addWidget(self.btn_toggle); l.addStretch(); self.setLayout(l)

        self.chk_descent = QCheckBox(); self.chk_wp = QCheckBox() 
        self.worker = RogueWorker(self); self.worker.state_signal.connect(self.update_btn_ui); self.worker.mode_signal.connect(self.update_mode_ui); self.worker.start()

    def get_coord(self, key, btn): self.temp_key = key; self.temp_btn = btn; self.temp_btn.setText("..."); QTimer.singleShot(3000, self._save_coord)
    def _save_coord(self): self.styx_coords[self.temp_key] = pyautogui.position(); self.temp_btn.setText("OK"); self.temp_btn.setStyleSheet("color:green"); self.temp_key = None
    def get_coord_shield(self, btn): self.temp_btn = btn; self.temp_btn.setText("3 sn..."); QTimer.singleShot(3000, self._save_shield)
    def _save_shield(self): self.shield_coord = pyautogui.position(); self.temp_btn.setText("OK"); self.temp_btn.setStyleSheet("color:green")
    def run_styx_combo(self): self.worker.styx_requested = True
    def trig_wp(self): self.worker.shield_requested = True
    def update_mode_ui(self, is_pk):
        if is_pk: self.lbl_mode_status.setText("MOD: PK (Full)"); self.lbl_mode_status.setStyleSheet("background-color: #C62828; color: white; font-weight: bold;")
        else: self.lbl_mode_status.setText("MOD: FARM"); self.lbl_mode_status.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold;")
    def sel_hp(self): self.sn = Snipper(); self.sn.target_type = 'hp'; self.sn.selection_finished.connect(self.on_sniped); self.sn.show()
    def on_sniped(self, x, y, w, h): self.hp_rect = {'x':x, 'y':y, 'w':w, 'h':h}; self.btn_hp_sel.setText("OK"); self.btn_hp_sel.setStyleSheet("color:green")
    def toggle_attack_state(self): 
        self.worker.active = not self.worker.active
        if self.worker.active: self.worker.reset_buffs()
        self.update_btn_ui(self.worker.active); self.global_state_signal.emit(self.worker.active)
    def update_btn_ui(self, is_active):
        if is_active: self.btn_toggle.setText("DURDUR (F11)"); self.btn_toggle.setStyleSheet("background-color: red; color: white; font-weight: bold;")
        else: self.btn_toggle.setText("BAŞLAT (F11)"); self.btn_toggle.setStyleSheet("background-color: green; color: white; font-weight: bold;")
    def toggle_spam(self, active): self.worker.is_attacking = active
    
    def trig_slide(self): pass
    def trig_vision(self): pass
    def trig_descent(self): pass
