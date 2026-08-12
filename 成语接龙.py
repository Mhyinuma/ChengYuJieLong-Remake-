import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import random
import time
import json
import os
import threading
import sys
import colorsys

# ---------- 资源路径处理（兼容 PyInstaller） ----------
def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

try:
    from pypinyin import lazy_pinyin, Style
except ImportError:
    print("缺少 pypinyin 库，请运行: pip install pypinyin")
    sys.exit(1)

try:
    import pygame
    PYGAME_AVAILABLE = True
except ImportError:
    PYGAME_AVAILABLE = False

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# ---------- 配置 ----------
IDIOM_API_URL = "https://cdn.jsdelivr.net/gh/chinese-poetry/chinese-poetry@master/idiom/idiom.json"
CACHE_FILE = "idiom_cache.json"
DATA_FILE = "idiom_game_data.json"
COLLECTION_FILE = "idiom_collection.json"
LOCAL_WORDS_FILE = "local_words.txt"

MINIMAL_IDIOMS = [
    "一心一意", "一马当先", "一鸣惊人", "一箭双雕", "一往无前",
    "两全其美", "三心二意", "三顾茅庐", "四面八方", "四通八达",
    "五光十色", "五湖四海", "六神无主", "七上八下", "八仙过海",
    "九牛一毛", "十全十美", "百折不挠", "千军万马", "万紫千红",
    "画龙点睛", "胸有成竹", "对牛弹琴", "掩耳盗铃", "守株待兔",
    "亡羊补牢", "坐井观天", "叶公好龙", "狐假虎威", "指鹿为马"
]

class MusicManager:
    def __init__(self):
        self.menu_music = resource_path("menu_music.wav")
        self.battle_music = resource_path("battle_music.wav")
        self.current = None
        self.volume = 0.5
        if PYGAME_AVAILABLE:
            try:
                pygame.mixer.init()
            except:
                pass

    def play(self, music_type, loop=True):
        if not PYGAME_AVAILABLE or music_type == self.current:
            return
        file_path = self.menu_music if music_type == "menu" else self.battle_music
        if not os.path.exists(file_path):
            return
        try:
            pygame.mixer.music.stop()
            pygame.mixer.music.load(file_path)
            pygame.mixer.music.set_volume(self.volume)
            pygame.mixer.music.play(-1 if loop else 0)
            self.current = music_type
        except:
            self.current = None

    def stop(self):
        if not PYGAME_AVAILABLE:
            return
        try:
            pygame.mixer.music.stop()
            self.current = None
        except:
            pass

    def set_volume(self, vol):
        self.volume = vol
        if PYGAME_AVAILABLE:
            try:
                pygame.mixer.music.set_volume(vol)
            except:
                pass

class IdiomGame(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("成语接龙大闯关")
        self.iconbitmap(resource_path("idiom.ico"))
        self.attributes('-fullscreen', True)
        self.attributes('-topmost', True)
        self.focus_locked = False
        self.bind("<FocusOut>", self.on_focus_out)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.configure(bg="#f0e6d3")

        self.idiom_list = []
        self.idiom_detail = {}
        self.loading_complete = False

        self.player_name = "玩家"
        self.difficulty = "普通"
        self.time_limit = 20
        self.score = 0
        self.streak = 0
        self.max_streak = 0
        self.history = []
        self.current_tail = ""
        self.current_tail_pinyin = ""
        self.round_active = False
        self.paused = False
        self.timer_id = None
        self.remaining_seconds = 0
        self.sound_enabled = True
        self.first_player = "电脑"
        self.collection = []
        self.load_collection()

        self.music = MusicManager()
        self.music_volume = tk.DoubleVar(value=0.5)

        self.style = ttk.Style()
        self.style.theme_use("clam")
        self.style.configure("TFrame", background="#f0e6d3")
        self.style.configure("TLabel", background="#f0e6d3", font=("微软雅黑", 11))
        self.style.configure("Title.TLabel", font=("微软雅黑", 22, "bold"), foreground="#4a2e1b")
        self.style.configure("Score.TLabel", font=("微软雅黑", 14, "bold"), foreground="#b7410e")
        self.style.configure("TButton", font=("微软雅黑", 11), padding=6)
        self.style.map("TButton", background=[("active", "#d9b382")])

        self.container = ttk.Frame(self)
        self.container.pack(fill="both", expand=True, padx=0, pady=0)

        self.frames = {}
        for F in (WelcomeFrame, GameFrame, ResultFrame, LeaderboardFrame, CollectionFrame):
            frame = F(self.container, self)
            self.frames[F] = frame
            frame.grid(row=0, column=0, sticky="nsew")
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

        self.show_frame(WelcomeFrame)
        self.after(100, self.load_leaderboard)
        threading.Thread(target=self.load_all_dictionaries, daemon=True).start()

    def on_focus_out(self, event):
        if not self.focus_locked:
            self.after(10, self.focus_force)

    def lock_focus(self):
        self.focus_locked = True

    def unlock_focus(self):
        self.focus_locked = False

    @staticmethod
    def get_pinyin(char):
        return lazy_pinyin(char, style=Style.NORMAL)[0]

    @staticmethod
    def get_first_pinyin(word):
        return lazy_pinyin(word[0], style=Style.NORMAL)[0]

    def play_sound(self, sound_type):
        if not self.sound_enabled:
            return
        try:
            import winsound
            if sound_type == "correct":
                winsound.Beep(1000, 100)
            elif sound_type == "wrong":
                winsound.Beep(400, 200)
            elif sound_type == "hint":
                winsound.Beep(600, 80)
            elif sound_type == "victory":
                winsound.Beep(1200, 300)
        except:
            pass

    def load_all_dictionaries(self):
        """加载在线成语库 + 本地 local_words.txt，合并去重"""
        idioms = []
        details = {}
        # 1. 尝试读取缓存
        try:
            if os.path.exists(CACHE_FILE):
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for item in data:
                    word = item.get("word", "")
                    if word:
                        idioms.append(word)
                        details[word] = {
                            "pinyin": item.get("pinyin", ""),
                            "explanation": item.get("explanation", ""),
                            "derivation": item.get("derivation", ""),
                            "example": item.get("example", "")
                        }
        except:
            pass

        # 2. 如果缓存不存在，在线下载
        if not idioms:
            try:
                import requests
                headers = {'User-Agent': 'Mozilla/5.0'}
                resp = requests.get(IDIOM_API_URL, timeout=15, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                with open(CACHE_FILE, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
                for item in data:
                    word = item.get("word", "")
                    if word:
                        idioms.append(word)
                        details[word] = {
                            "pinyin": item.get("pinyin", ""),
                            "explanation": item.get("explanation", ""),
                            "derivation": item.get("derivation", ""),
                            "example": item.get("example", "")
                        }
            except Exception as e:
                print(f"在线成语库加载失败：{e}")
                idioms = MINIMAL_IDIOMS.copy()
                details = {}

        # 3. 读取本地 local_words.txt（支持 utf-8/gbk 自动识别）
        local_words = []
        try:
            local_path = resource_path(LOCAL_WORDS_FILE)
            if os.path.exists(local_path):
                content = None
                for enc in ['utf-8', 'gbk', 'gb2312']:
                    try:
                        with open(local_path, 'r', encoding=enc) as f:
                            content = f.read()
                        break
                    except UnicodeDecodeError:
                        continue
                if content is None:
                    raise Exception("无法识别文件编码")
                for line in content.splitlines():
                    w = line.strip()
                    if w and len(w) >= 2:
                        local_words.append(w)
        except Exception as e:
            print(f"读取本地词库失败：{e}")

        # 4. 合并去重
        all_set = set(idioms)
        for w in local_words:
            if w not in all_set:
                idioms.append(w)
                all_set.add(w)

        self.idiom_list = idioms
        self.idiom_detail = details
        self.loading_complete = True
        self.after(0, self.update_loading_status)

    def update_loading_status(self):
        welcome = self.frames[WelcomeFrame]
        if hasattr(welcome, "loading_label"):
            welcome.loading_label.config(text="词库已就绪！" if self.loading_complete else "词库加载中...")

    def get_idiom_detail(self, idiom):
        return self.idiom_detail.get(idiom, {})

    def lookup_idiom(self, idiom):
        detail = self.get_idiom_detail(idiom)
        if detail:
            return f"【{idiom}】\n拼音：{detail.get('pinyin','')}\n释义：{detail.get('explanation','')}\n出处：{detail.get('derivation','')}\n示例：{detail.get('example','')}"
        else:
            return f"【{idiom}】\n该词存在于词库中，但无详细释义。"

    def wait_for_idioms(self):
        if not self.loading_complete:
            messagebox.showinfo("请稍候", "词库正在加载中，请稍后重试。")
            return False
        return True

    def show_frame(self, frame_class):
        current = [f for f in self.frames.values() if f.winfo_ismapped()]
        for f in current:
            if hasattr(f, 'on_hide'):
                f.on_hide()
        frame = self.frames[frame_class]
        frame.tkraise()
        if hasattr(frame, "on_show"):
            frame.on_show()

    def start_game(self, difficulty, player_name, first_player):
        if not self.wait_for_idioms():
            return
        self.difficulty = difficulty
        self.player_name = player_name or "玩家"
        self.first_player = first_player
        self.score = 0
        self.streak = 0
        self.max_streak = 0
        self.history = []
        self.current_tail = ""
        self.current_tail_pinyin = ""
        self.round_active = False
        self.paused = False
        if self.difficulty == "简单":
            self.time_limit = 30
        elif self.difficulty == "普通":
            self.time_limit = 20
        else:
            self.time_limit = 12
        self.show_frame(GameFrame)

    def end_game(self, win=False, reason=""):
        self.round_active = False
        self.paused = False
        if self.timer_id:
            self.after_cancel(self.timer_id)
            self.timer_id = None
        if win:
            self.play_sound("victory")
        self.update_leaderboard()
        self.music.stop()
        self.show_frame(ResultFrame)
        self.frames[ResultFrame].set_result(win, reason, self.score, self.max_streak)

    def get_possible_answers(self):
        if not self.current_tail:
            return []
        pinyin = self.current_tail_pinyin
        return [w for w in self.idiom_list if w not in self.history and self.get_first_pinyin(w) == pinyin][:5]

    def fail_with_hint(self, reason):
        possible = self.get_possible_answers()
        if possible:
            hint_text = "你可以接的词语例如：" + "、".join(possible)
        else:
            hint_text = "词库中已无可用词语。"
        messagebox.showinfo("再接再厉", f"{reason}\n{hint_text}")
        self.end_game(win=False, reason=reason)

    def computer_turn(self):
        if not self.current_tail:
            return
        target_pinyin = self.current_tail_pinyin
        possible = [idiom for idiom in self.idiom_list
                    if idiom not in self.history
                    and self.get_first_pinyin(idiom) == target_pinyin]
        if not possible:
            self.score += 20
            self.end_game(win=True, reason="电脑接不上啦，你赢了！")
            return
        computer_idiom = random.choice(possible)
        self.history.append(computer_idiom)
        self.current_tail = computer_idiom[-1]
        self.current_tail_pinyin = self.get_pinyin(self.current_tail)
        game_frame = self.frames[GameFrame]
        game_frame.add_dialog("电脑", computer_idiom, detail=self.get_idiom_detail(computer_idiom))
        game_frame.update_status(f"请以拼音“{self.current_tail_pinyin}”开头输入词语")
        self.reset_timer()

    def validate_player_input(self, input_idiom):
        input_idiom = input_idiom.strip()
        if not input_idiom:
            return "请输入词语"
        if input_idiom in self.history:
            return "该词语已经使用过了"
        if input_idiom not in self.idiom_list:
            return "这不是一个有效词语（不在词库中）"
        if self.history:
            if self.get_first_pinyin(input_idiom) != self.current_tail_pinyin:
                return f"词语首字拼音需为“{self.current_tail_pinyin}”"
        return None

    def player_submit(self, input_idiom):
        if not self.round_active or self.paused:
            return
        error = self.validate_player_input(input_idiom)
        if error:
            self.play_sound("wrong")
            messagebox.showwarning("不符合规则", error)
            return
        if self.timer_id:
            self.after_cancel(self.timer_id)
            self.timer_id = None
        self.history.append(input_idiom)
        if self.history:
            self.streak += 1
            if self.streak > self.max_streak:
                self.max_streak = self.streak
        bonus = min(self.streak - 1, 5) * 2 if self.history else 0
        self.score += 10 + bonus
        self.current_tail = input_idiom[-1]
        self.current_tail_pinyin = self.get_pinyin(self.current_tail)
        game_frame = self.frames[GameFrame]
        game_frame.add_dialog(self.player_name, input_idiom, detail=self.get_idiom_detail(input_idiom))
        game_frame.update_score(self.score, self.streak)
        self.play_sound("correct")
        self.after(800, self.computer_turn)

    def use_hint(self):
        if self.score < 5:
            messagebox.showinfo("提示", "分数不足，使用提示需要5分")
            return
        possible = self.get_possible_answers()
        if not possible:
            messagebox.showinfo("提示", "词库中已无可用词语，你即将获胜！")
            return
        hint = random.choice(possible)
        self.score -= 5
        self.streak = 0
        game_frame = self.frames[GameFrame]
        game_frame.update_score(self.score, self.streak)
        game_frame.add_dialog("提示", f"可以试试：{hint}", is_hint=True)
        self.play_sound("hint")
        messagebox.showinfo("提示", f"建议词语：{hint}")

    def reset_timer(self):
        if self.timer_id:
            self.after_cancel(self.timer_id)
        self.remaining_seconds = self.time_limit
        game_frame = self.frames[GameFrame]
        game_frame.update_timer(self.remaining_seconds)
        self.timer_id = self.after(1000, self.countdown)

    def countdown(self):
        if self.paused:
            self.timer_id = self.after(1000, self.countdown)
            return
        self.remaining_seconds -= 1
        game_frame = self.frames[GameFrame]
        game_frame.update_timer(self.remaining_seconds)
        if self.remaining_seconds <= 0:
            self.round_active = False
            self.fail_with_hint("时间到！你没能接上词语")
        else:
            self.timer_id = self.after(1000, self.countdown)

    def toggle_pause(self):
        self.paused = not self.paused
        game_frame = self.frames[GameFrame]
        game_frame.update_pause_status(self.paused)

    def add_to_collection(self, idiom):
        if idiom not in self.collection:
            self.collection.append(idiom)
            self.save_collection()
            return True
        return False

    def remove_from_collection(self, idiom):
        if idiom in self.collection:
            self.collection.remove(idiom)
            self.save_collection()
            return True
        return False

    def load_collection(self):
        if not os.path.exists(COLLECTION_FILE):
            self.collection = []
            return
        try:
            with open(COLLECTION_FILE, "r", encoding="utf-8") as f:
                self.collection = json.load(f)
        except:
            self.collection = []

    def save_collection(self):
        with open(COLLECTION_FILE, "w", encoding="utf-8") as f:
            json.dump(self.collection, f, ensure_ascii=False)

    def load_leaderboard(self):
        if not os.path.exists(DATA_FILE):
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump([], f)
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                self.leaderboard = json.load(f)
        except:
            self.leaderboard = []

    def update_leaderboard(self):
        entry = {"name": self.player_name, "score": self.score, "difficulty": self.difficulty,
                 "max_streak": self.max_streak,
                 "time": time.strftime("%Y-%m-%d %H:%M")}
        self.leaderboard.append(entry)
        self.leaderboard.sort(key=lambda x: x["score"], reverse=True)
        self.leaderboard = self.leaderboard[:20]
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(self.leaderboard, f, ensure_ascii=False, indent=2)

    def on_close(self):
        self.music.stop()
        if messagebox.askokcancel("退出", "确定退出游戏吗？"):
            self.destroy()

# ---------- 欢迎界面（流彩呼吸标题） ----------
class WelcomeFrame(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.canvas = tk.Canvas(self, highlightthickness=0, bg='#f0e6d3')
        self.canvas.pack(fill="both", expand=True)
        self.bg_image_id = None
        self.bg_photo = None
        self.original_bg = None
        self._resize_job = None
        self._hue = 0.0
        self._breathe = 0.0
        self._breathing_dir = 1

        self.title_id = self.canvas.create_text(0, 0, text="成 语 接 龙 大 闯 关",
                                                font=("微软雅黑", 32, "bold"), fill="#4a2e1b")
        self.subtitle_id = self.canvas.create_text(0, 0, text="🐉  🀄  📜",
                                                   font=("Segoe UI Emoji", 30))
        self.start_btn = ttk.Button(self.canvas, text="⚔️  开始游戏  ⚔️", style="Big.TButton",
                                    command=self.start_game)
        self.btn_id = self.canvas.create_window(0, 0, window=self.start_btn, anchor="center")
        self.controller.style.configure("Big.TButton", font=("微软雅黑", 18, "bold"), padding=20)

        settings_frame = ttk.Frame(self.canvas, style="Transparent.TFrame")
        self.controller.style.configure("Transparent.TFrame", background="", borderwidth=0)
        self.settings_id = self.canvas.create_window(0, 0, window=settings_frame, anchor="center")
        ttk.Label(settings_frame, text="昵称", style="TLabel").pack(side=tk.LEFT, padx=10)
        self.name_var = tk.StringVar(value="玩家")
        ttk.Entry(settings_frame, textvariable=self.name_var, width=10, font=("微软雅黑", 11)).pack(side=tk.LEFT, padx=5)
        ttk.Label(settings_frame, text="难度", style="TLabel").pack(side=tk.LEFT, padx=(20, 5))
        self.diff_var = tk.StringVar(value="普通")
        for d in ("简单", "普通", "困难"):
            ttk.Radiobutton(settings_frame, text=d, variable=self.diff_var, value=d).pack(side=tk.LEFT, padx=3)
        ttk.Label(settings_frame, text="先手", style="TLabel").pack(side=tk.LEFT, padx=(20, 5))
        self.first_var = tk.StringVar(value="电脑")
        for f in ("电脑", "玩家"):
            ttk.Radiobutton(settings_frame, text=f, variable=self.first_var, value=f).pack(side=tk.LEFT, padx=3)
        self.sound_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(settings_frame, text="音效", variable=self.sound_var,
                        command=lambda: setattr(controller, "sound_enabled", self.sound_var.get())).pack(side=tk.LEFT, padx=(20, 5))
        ttk.Scale(settings_frame, from_=0, to=1, variable=controller.music_volume, orient=tk.HORIZONTAL, length=80,
                  command=self.on_volume_change).pack(side=tk.LEFT, padx=5)

        self.toolbar = ttk.Frame(self.canvas, style="Transparent.TFrame")
        self.toolbar_id = self.canvas.create_window(0, 0, window=self.toolbar, anchor="ne")
        ttk.Button(self.toolbar, text="🏆 排行", style="TButton",
                   command=lambda: controller.show_frame(LeaderboardFrame)).pack(side=tk.LEFT, padx=3)
        ttk.Button(self.toolbar, text="❤️ 收藏", style="TButton",
                   command=lambda: controller.show_frame(CollectionFrame)).pack(side=tk.LEFT, padx=3)
        ttk.Button(self.toolbar, text="🔍 查询", style="TButton",
                   command=self.query_idiom).pack(side=tk.LEFT, padx=3)
        ttk.Button(self.toolbar, text="🚪 退出", style="TButton",
                   command=controller.on_close).pack(side=tk.LEFT, padx=3)

        self.loading_label = ttk.Label(self.canvas, text="词库加载中...", style="TLabel")
        self.loading_id = self.canvas.create_window(0, 0, window=self.loading_label, anchor="center")

        self.bind("<Configure>", self._on_configure_delayed)
        self.animate_title()

    def animate_title(self):
        self._hue = (self._hue + 0.003) % 1.0
        self._breathe += 0.02 * self._breathing_dir
        if self._breathe >= 1.0:
            self._breathe = 1.0
            self._breathing_dir = -1
        elif self._breathe <= 0.0:
            self._breathe = 0.0
            self._breathing_dir = 1
        r, g, b = colorsys.hsv_to_rgb(self._hue, 0.9, 0.7 + self._breathe * 0.3)
        color = f'#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}'
        self.canvas.itemconfig(self.title_id, fill=color)
        self._anim_job = self.after(30, self.animate_title)

    def stop_animation(self):
        if hasattr(self, '_anim_job'):
            self.after_cancel(self._anim_job)

    def on_show(self):
        if self.controller.music.current != "menu":
            self.controller.music.play("menu")
        self.after(50, lambda: self.load_background(self.canvas.winfo_width(), self.canvas.winfo_height()))
        self.loading_label.config(text="词库已就绪！" if self.controller.loading_complete else "词库加载中...")
        self._hue = 0.0
        self._breathe = 0.0
        self._breathing_dir = 1
        self.animate_title()

    def on_hide(self):
        self.stop_animation()

    def _on_configure_delayed(self, event):
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(100, self._do_resize, event.width, event.height)

    def _do_resize(self, w, h):
        self.load_background(w, h)
        title_y = h // 6
        self.canvas.coords(self.title_id, w // 2, title_y)
        self.canvas.coords(self.subtitle_id, w // 2, title_y + 55)
        self.canvas.coords(self.btn_id, w // 2, h // 2)
        self.canvas.coords(self.settings_id, w // 2, h - 60)
        self.canvas.coords(self.toolbar_id, w - 20, 20)
        self.canvas.coords(self.loading_id, w // 2, h // 2 + 80)

    def load_background(self, w, h):
        if not PIL_AVAILABLE:
            return
        bg_path = resource_path("background.png")
        if self.original_bg is None and os.path.exists(bg_path):
            try:
                self.original_bg = Image.open(bg_path)
            except:
                return
        if self.original_bg:
            try:
                resized = self.original_bg.resize((w, h), Image.LANCZOS)
                self.bg_photo = ImageTk.PhotoImage(resized)
                if self.bg_image_id is None:
                    self.bg_image_id = self.canvas.create_image(0, 0, image=self.bg_photo, anchor="nw")
                else:
                    self.canvas.itemconfig(self.bg_image_id, image=self.bg_photo)
                self.canvas.tag_lower(self.bg_image_id)
            except:
                pass

    def on_volume_change(self, val):
        self.controller.music.set_volume(float(val))

    def start_game(self):
        self.stop_animation()
        name = self.name_var.get().strip()
        diff = self.diff_var.get()
        first = self.first_var.get()
        self.controller.start_game(diff, name, first)

    def query_idiom(self):
        if not self.controller.loading_complete:
            messagebox.showinfo("提示", "词库正在加载，请稍后再试")
            return
        self.controller.lock_focus()
        dialog = tk.Toplevel(self)
        dialog.title("查询成语/词语")
        dialog.geometry("300x120")
        dialog.resizable(False, False)
        dialog.attributes('-topmost', True)
        dialog.grab_set()
        dialog.configure(bg='#f0e6d3')
        tk.Label(dialog, text="请输入要查询的词语：", bg='#f0e6d3', font=("微软雅黑", 11)).pack(pady=10)
        entry_var = tk.StringVar()
        entry = ttk.Entry(dialog, textvariable=entry_var, width=20, font=("微软雅黑", 12))
        entry.pack(pady=5)
        entry.focus_set()
        def do_query():
            idiom = entry_var.get().strip()
            if idiom:
                result = self.controller.lookup_idiom(idiom)
                if result:
                    messagebox.showinfo("详情", result, parent=dialog)
                else:
                    messagebox.showinfo("查询结果", f"未找到词语“{idiom}”的信息。", parent=dialog)
            dialog.destroy()
            self.controller.unlock_focus()
        entry.bind("<Return>", lambda e: do_query())
        ttk.Button(dialog, text="查询", command=do_query, width=10).pack(pady=5)
        dialog.protocol("WM_DELETE_WINDOW", lambda: (self.controller.unlock_focus(), dialog.destroy()))

# ---------- 游戏界面 ----------
class GameFrame(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.bg_image_id = None
        self.bg_photo = None
        self.original_bg = None
        self._resize_job = None

        self.mystery_step = 0
        self.mystery_active = False
        self.mystery_btn = None
        self.finger_item = None
        self.finger_text = None

        self.canvas = tk.Canvas(self, highlightthickness=0, bg='#f0e6d3')
        self.canvas.pack(fill="both", expand=True)

        top = ttk.Frame(self.canvas, style="GameTop.TFrame")
        self.controller.style.configure("GameTop.TFrame", background="", borderwidth=0)
        self.top_id = self.canvas.create_window(0, 0, window=top, anchor="nw")
        self.score_label = ttk.Label(top, text="得分：0", style="Score.TLabel", background="")
        self.score_label.pack(side=tk.LEFT, padx=10)
        self.streak_label = ttk.Label(top, text="连击：0", font=("微软雅黑", 12, "bold"), foreground="#d2691e", background="")
        self.streak_label.pack(side=tk.LEFT, padx=10)
        self.tail_label = ttk.Label(top, text="等待开始...", font=("微软雅黑", 12, "italic"), foreground="#2f4f4f", background="")
        self.tail_label.pack(side=tk.LEFT, padx=20)
        timer_frame = ttk.Frame(top, style="GameTop.TFrame")
        timer_frame.pack(side=tk.RIGHT, padx=10)
        self.timer_label = ttk.Label(timer_frame, text="剩余：20秒", font=("微软雅黑", 13, "bold"), foreground="#b22222", background="")
        self.timer_label.pack(side=tk.LEFT)
        self.pause_label = ttk.Label(timer_frame, text="", font=("微软雅黑", 12, "bold"), foreground="#0000cd", background="")
        self.pause_label.pack(side=tk.LEFT, padx=5)
        self.progress = ttk.Progressbar(timer_frame, orient=tk.HORIZONTAL, length=100, mode='determinate')
        self.progress.pack(side=tk.LEFT, padx=5)
        self.progress_max = 100

        self.chat_bg_rect = self.canvas.create_rectangle(0, 0, 0, 0, fill="#f0f0f0", stipple="gray25", outline="")
        self.chat_frame = tk.Frame(self.canvas, bg='', bd=0, highlightthickness=0)
        self.chat_frame_id = self.canvas.create_window(0, 0, window=self.chat_frame, anchor="nw")
        self.chat_area = scrolledtext.ScrolledText(
            self.chat_frame, wrap=tk.WORD, width=70, height=14,
            font=("微软雅黑", 12), state="disabled",
            bg="#f0f0f0", fg="#333333", relief="flat", borderwidth=0,
            padx=0, pady=0, highlightthickness=0, insertbackground="black"
        )
        self.chat_area.pack(fill="both", expand=True)
        self.chat_area.tag_config("player", foreground="#006400", font=("微软雅黑", 12, "bold"))
        self.chat_area.tag_config("computer", foreground="#8b0000", font=("微软雅黑", 12, "bold"))
        self.chat_area.tag_config("hint", foreground="#ff8c00", font=("微软雅黑", 11, "italic"))
        self.chat_area.tag_config("system", foreground="#4a4a4a", font=("微软雅黑", 11))
        self.chat_area.bind("<Button-1>", self.on_chat_click)
        self.chat_idioms = []

        input_frame = ttk.Frame(self.canvas, style="GameInput.TFrame")
        self.controller.style.configure("GameInput.TFrame", background="", borderwidth=0)
        self.input_id = self.canvas.create_window(0, 0, window=input_frame, anchor="center")
        ttk.Label(input_frame, text="输入词语：", background="").pack(side=tk.LEFT, padx=5)
        self.input_var = tk.StringVar()
        self.input_entry = ttk.Entry(input_frame, textvariable=self.input_var, width=25, font=("微软雅黑", 13))
        self.input_entry.pack(side=tk.LEFT, padx=5)
        self.input_entry.bind("<Return>", lambda e: self.submit())
        self.input_entry.focus_set()
        ttk.Button(input_frame, text="提交", command=self.submit, width=8).pack(side=tk.LEFT, padx=5)
        ttk.Button(input_frame, text="提示 (-5分)", command=self.hint, width=12).pack(side=tk.LEFT, padx=5)
        ttk.Button(input_frame, text="暂停/继续", command=self.toggle_pause, width=10).pack(side=tk.LEFT, padx=5)

        corner_frame = ttk.Frame(self.canvas, style="GameCorner.TFrame")
        self.controller.style.configure("GameCorner.TFrame", background="", borderwidth=0)
        self.corner_id = self.canvas.create_window(0, 0, window=corner_frame, anchor="se")
        ttk.Button(corner_frame, text="收藏此词语", command=self.collect_last, width=12).pack(side=tk.LEFT, padx=3)
        ttk.Button(corner_frame, text="结束游戏", command=self.quit_game, width=10).pack(side=tk.LEFT, padx=3)

        self.mystery_btn = ttk.Button(self.canvas, text="✨ 神秘助力", style="TButton",
                                      command=self.start_mystery)
        self.mystery_btn_id = self.canvas.create_window(0, 0, window=self.mystery_btn, anchor="ne")

        self.bind("<Configure>", self._on_configure_delayed)

    def _on_configure_delayed(self, event):
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(100, self._do_resize, event.width, event.height)

    def _do_resize(self, w, h):
        self.load_background(w, h)
        self.canvas.coords(self.top_id, 10, 10)
        chat_w = int(w * 0.8)
        chat_h = int(h * 0.55)
        chat_x = (w - chat_w) // 2
        chat_y = int(h * 0.15)
        self.canvas.coords(self.chat_bg_rect, chat_x, chat_y, chat_x + chat_w, chat_y + chat_h)
        self.canvas.coords(self.chat_frame_id, chat_x, chat_y)
        self.chat_frame.config(width=chat_w, height=chat_h)
        input_y = chat_y + chat_h + 15
        self.canvas.coords(self.input_id, w // 2, input_y)
        self.canvas.coords(self.corner_id, w - 20, h - 20)
        self.canvas.coords(self.mystery_btn_id, w - 20, 80)

    def load_background(self, w, h):
        if not PIL_AVAILABLE:
            return
        bg_path = resource_path("battle_bg.png")
        if self.original_bg is None and os.path.exists(bg_path):
            try:
                self.original_bg = Image.open(bg_path)
            except:
                return
        if self.original_bg:
            try:
                resized = self.original_bg.resize((w, h), Image.LANCZOS)
                self.bg_photo = ImageTk.PhotoImage(resized)
                if self.bg_image_id is None:
                    self.bg_image_id = self.canvas.create_image(0, 0, image=self.bg_photo, anchor="nw")
                else:
                    self.canvas.itemconfig(self.bg_image_id, image=self.bg_photo)
                self.canvas.tag_lower(self.bg_image_id)
            except:
                pass

    def on_show(self):
        self.clear_chat()
        self.update_score(self.controller.score, 0)
        self.controller.round_active = True
        self.controller.paused = False
        self.controller.history = []
        self.chat_idioms = []
        self.update_pause_status(False)
        self.input_var.set("")
        self.input_entry.focus_set()
        self.mystery_step = 0
        self.mystery_active = False
        self.mystery_btn.config(state="normal")
        if self.finger_item:
            self.canvas.delete(self.finger_item)
            self.finger_item = None
        if self.finger_text:
            self.canvas.delete(self.finger_text)
            self.finger_text = None

        if self.controller.first_player == "电脑":
            start_idiom = random.choice(self.controller.idiom_list)
            self.controller.history.append(start_idiom)
            self.controller.current_tail = start_idiom[-1]
            self.controller.current_tail_pinyin = self.controller.get_pinyin(self.controller.current_tail)
            self.add_dialog("电脑", start_idiom, detail=self.controller.get_idiom_detail(start_idiom))
            self.update_status(f"请以拼音“{self.controller.current_tail_pinyin}”开头输入词语")
            self.controller.reset_timer()
        else:
            self.controller.current_tail = ""
            self.controller.current_tail_pinyin = ""
            self.update_status("请任意输入一个词语开始接龙")
            self.controller.reset_timer()
        if self.controller.music.current != "battle":
            self.controller.music.play("battle")
        self.after(50, lambda: self.load_background(self.canvas.winfo_width(), self.canvas.winfo_height()))

    def clear_chat(self):
        self.chat_area.config(state="normal")
        self.chat_area.delete(1.0, tk.END)
        self.chat_area.config(state="disabled")
        self.chat_idioms = []

    def add_dialog(self, speaker, text, detail=None, is_hint=False):
        self.chat_area.config(state="normal")
        if speaker in (self.controller.player_name, "玩家"):
            tag = "player"
        elif speaker == "电脑":
            tag = "computer"
        elif is_hint:
            tag = "hint"
        else:
            tag = "system"
        self.chat_area.insert(tk.END, f"{speaker}：{text}\n", tag)
        self.chat_idioms.append({"idiom": text if not is_hint else "", "detail": detail})
        self.chat_area.see(tk.END)
        self.chat_area.config(state="disabled")

    def update_status(self, text):
        self.tail_label.config(text=text)

    def update_score(self, score, streak):
        self.score_label.config(text=f"得分：{score}")
        self.streak_label.config(text=f"连击：{streak}")

    def update_timer(self, seconds):
        self.timer_label.config(text=f"剩余：{seconds}秒")
        progress_val = int((seconds / self.controller.time_limit) * self.progress_max)
        self.progress['value'] = progress_val
        if seconds <= 5:
            self.timer_label.config(foreground="red")
        else:
            self.timer_label.config(foreground="#b22222")

    def update_pause_status(self, paused):
        self.pause_label.config(text="[暂停中]" if paused else "")

    def submit(self):
        idiom = self.input_var.get().strip()
        if idiom:
            self.controller.player_submit(idiom)
            self.input_var.set("")
        self.input_entry.focus_set()

    def hint(self):
        self.controller.use_hint()

    def toggle_pause(self):
        self.controller.toggle_pause()

    def collect_last(self):
        if self.chat_idioms:
            last = self.chat_idioms[-1].get("idiom")
            if last and last not in ("", "可以试试："):
                if self.controller.add_to_collection(last):
                    messagebox.showinfo("收藏", f"已将“{last}”加入收藏")
                else:
                    messagebox.showinfo("收藏", "该词语已在收藏中")
            else:
                messagebox.showinfo("收藏", "暂无词语可收藏")

    def quit_game(self):
        if messagebox.askyesno("结束", "确定要结束当前游戏吗？"):
            self.controller.round_active = False
            self.controller.paused = False
            if self.controller.timer_id:
                self.controller.after_cancel(self.controller.timer_id)
                self.controller.timer_id = None
            self.controller.fail_with_hint("你选择了结束游戏")

    def on_chat_click(self, event):
        index = self.chat_area.index(f"@{event.x},{event.y}")
        line = int(index.split('.')[0])
        if 1 <= line <= len(self.chat_idioms):
            info = self.chat_idioms[line-1]
            idiom = info.get("idiom")
            detail = info.get("detail", {})
            if idiom and detail:
                msg = f"【{idiom}】\n拼音：{detail.get('pinyin','')}\n释义：{detail.get('explanation','')}\n出处：{detail.get('derivation','')}\n示例：{detail.get('example','')}"
                messagebox.showinfo("详情", msg)

    def start_mystery(self):
        if self.mystery_active or not self.controller.round_active:
            return
        self.controller.paused = True
        self.update_pause_status(True)
        self.mystery_active = True
        self.mystery_step = 0
        self.mystery_btn.config(state="disabled")
        self.controller.lock_focus()
        self._ask_mystery(1)

    def _ask_mystery(self, step):
        self.mystery_step = step
        base_w, base_h = 320, 160
        w = base_w + (step - 1) * 50
        h = base_h + (step - 1) * 40
        red = 220 - (step - 1) * 40
        bg = f"#{red:02x}3030" if red > 0 else "#ff0000"

        dialog = tk.Toplevel(self)
        dialog.title("神秘助力")
        dialog.geometry(f"{w}x{h}+{self.winfo_screenwidth()//2 - w//2}+{self.winfo_screenheight()//2 - h//2}")
        dialog.resizable(False, False)
        dialog.configure(bg=bg)
        dialog.attributes('-topmost', True)
        dialog.grab_set()

        tk.Label(dialog, text=f"第{step}次：确定使用神秘助力？", font=("微软雅黑", 14, "bold"),
                 bg=bg, fg="white").pack(pady=20)

        btn_frame = tk.Frame(dialog, bg=bg)
        btn_frame.pack(pady=10)
        no_size = max(12 - (step - 1) * 3, 6)
        tk.Button(btn_frame, text="滚", font=("微软雅黑", no_size), width=8,
                  command=lambda: self._on_mystery_no(dialog)).pack(side=tk.LEFT, padx=20)
        tk.Button(btn_frame, text="是", font=("微软雅黑", 12, "bold"), width=8,
                  command=lambda: self._on_mystery_yes(dialog)).pack(side=tk.LEFT, padx=20)
        dialog.protocol("WM_DELETE_WINDOW", lambda: self._on_mystery_no(dialog))

    def _on_mystery_yes(self, dialog):
        dialog.destroy()
        self.controller.unlock_focus()
        if self.mystery_step >= 3:
            self.mystery_active = False
            self.mystery_btn.config(state="normal")
            self.controller.end_game(win=True, reason="神秘力量助你获胜！")
        else:
            self._ask_mystery(self.mystery_step + 1)

    def _on_mystery_no(self, dialog):
        dialog.destroy()
        self.controller.unlock_focus()
        self.mystery_active = False
        self.mystery_btn.config(state="normal")
        self._show_finger_on_canvas()

    def _show_finger_on_canvas(self):
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        self.finger_item = self.canvas.create_text(w // 2, h // 2 - 40,
                                                   text="🖕",
                                                   font=("Segoe UI Emoji", 350), fill="red", anchor="center")
        self.finger_text = self.canvas.create_text(w // 2, h // 2 + 100,
                                                   text="滚！！！",
                                                   font=("微软雅黑", 100, "bold"), fill="white", anchor="center")
        self.after(3000, self._remove_finger)

    def _remove_finger(self):
        if self.finger_item:
            self.canvas.delete(self.finger_item)
            self.finger_item = None
        if self.finger_text:
            self.canvas.delete(self.finger_text)
            self.finger_text = None
        self.controller.paused = False
        self.update_pause_status(False)
        self.mystery_step = 0
        self.mystery_active = False

class ResultFrame(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.bg_image_id = None
        self.bg_photo = None
        self.original_bg = None
        self._resize_job = None

        self.canvas = tk.Canvas(self, highlightthickness=0, bg='#f0e6d3')
        self.canvas.pack(fill="both", expand=True)

        self.title_id = self.canvas.create_text(0, 0, text="", font=("微软雅黑", 26, "bold"), anchor="center")
        self.reason_id = self.canvas.create_text(0, 0, text="", font=("微软雅黑", 14), fill="#333", anchor="center")
        self.score_id = self.canvas.create_text(0, 0, text="", font=("微软雅黑", 20, "bold"), fill="#b7410e", anchor="center")
        self.streak_id = self.canvas.create_text(0, 0, text="", font=("微软雅黑", 13), fill="#4a2e1b", anchor="center")

        btn_frame = ttk.Frame(self.canvas, style="ResultBtn.TFrame")
        self.controller.style.configure("ResultBtn.TFrame", background="", borderwidth=0)
        self.btn_id = self.canvas.create_window(0, 0, window=btn_frame, anchor="center")
        ttk.Button(btn_frame, text="再来一局", command=self.play_again, width=15).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="返回主菜单", command=lambda: controller.show_frame(WelcomeFrame), width=15).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="排行榜", command=lambda: controller.show_frame(LeaderboardFrame), width=15).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="查看对局记录", command=self.show_history, width=15).pack(side=tk.LEFT, padx=10)

        self.bind("<Configure>", self._on_configure_delayed)

    def _on_configure_delayed(self, event):
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(100, self._do_resize, event.width, event.height)

    def _do_resize(self, w, h):
        self.load_background(w, h)
        center_y = h // 3
        self.canvas.coords(self.title_id, w // 2, center_y)
        self.canvas.coords(self.reason_id, w // 2, center_y + 40)
        self.canvas.coords(self.score_id, w // 2, center_y + 80)
        self.canvas.coords(self.streak_id, w // 2, center_y + 115)
        self.canvas.coords(self.btn_id, w // 2, center_y + 170)

    def load_background(self, w, h):
        if not PIL_AVAILABLE:
            return
        bg_file = resource_path("result_bg.png")
        if not os.path.exists(bg_file):
            bg_file = resource_path("background.png")
        if self.original_bg is None and os.path.exists(bg_file):
            try:
                self.original_bg = Image.open(bg_file)
            except:
                return
        if self.original_bg:
            try:
                resized = self.original_bg.resize((w, h), Image.LANCZOS)
                self.bg_photo = ImageTk.PhotoImage(resized)
                if self.bg_image_id is None:
                    self.bg_image_id = self.canvas.create_image(0, 0, image=self.bg_photo, anchor="nw")
                else:
                    self.canvas.itemconfig(self.bg_image_id, image=self.bg_photo)
                self.canvas.tag_lower(self.bg_image_id)
            except:
                pass

    def set_result(self, win, reason, score, max_streak):
        if win:
            self.canvas.itemconfig(self.title_id, text="🎉 恭喜获胜！ 🎉", fill="#2e8b57")
        else:
            self.canvas.itemconfig(self.title_id, text="💔 挑战失败", fill="#b22222")
        self.canvas.itemconfig(self.reason_id, text=reason)
        self.canvas.itemconfig(self.score_id, text=f"最终得分：{score}")
        self.canvas.itemconfig(self.streak_id, text=f"最高连击：{max_streak}")

    def on_show(self):
        self.after(50, lambda: self.load_background(self.canvas.winfo_width(), self.canvas.winfo_height()))

    def play_again(self):
        self.controller.start_game(self.controller.difficulty, self.controller.player_name,
                                   self.controller.first_player)

    def show_history(self):
        if not self.controller.history:
            messagebox.showinfo("记录", "本局暂无接龙记录")
            return
        history_str = " → ".join(self.controller.history)
        top = tk.Toplevel(self)
        top.title("对局记录")
        top.geometry("600x400")
        text = scrolledtext.ScrolledText(top, wrap=tk.WORD, font=("微软雅黑", 12))
        text.pack(fill="both", expand=True, padx=10, pady=10)
        text.insert(tk.END, history_str)
        text.config(state="disabled")

class LeaderboardFrame(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        ttk.Label(self, text="🏆 排行榜 TOP 20", style="Title.TLabel").pack(pady=15)
        filter_frame = ttk.Frame(self)
        filter_frame.pack(pady=5)
        ttk.Label(filter_frame, text="按难度筛选：").pack(side=tk.LEFT, padx=5)
        self.filter_var = tk.StringVar(value="全部")
        combo = ttk.Combobox(filter_frame, textvariable=self.filter_var, values=["全部", "简单", "普通", "困难"], state="readonly", width=10)
        combo.pack(side=tk.LEFT, padx=5)
        combo.bind("<<ComboboxSelected>>", lambda e: self.load_data())
        list_frame = ttk.Frame(self)
        list_frame.pack(fill="both", expand=True, padx=30, pady=10)
        columns = ("排名", "昵称", "得分", "难度", "最高连击", "时间")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=12)
        self.tree.heading("排名", text="排名")
        self.tree.heading("昵称", text="昵称")
        self.tree.heading("得分", text="得分")
        self.tree.heading("难度", text="难度")
        self.tree.heading("最高连击", text="最高连击")
        self.tree.heading("时间", text="时间")
        self.tree.column("排名", width=50, anchor="center")
        self.tree.column("昵称", width=100)
        self.tree.column("得分", width=70, anchor="center")
        self.tree.column("难度", width=70, anchor="center")
        self.tree.column("最高连击", width=80, anchor="center")
        self.tree.column("时间", width=130, anchor="center")
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        btn_frame = ttk.Frame(self)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="返回主菜单", command=lambda: controller.show_frame(WelcomeFrame), width=15).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="清空排行榜", command=self.clear_leaderboard, width=15).pack(side=tk.LEFT, padx=10)

    def on_show(self):
        self.load_data()

    def load_data(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except:
            data = []
        difficulty_filter = self.filter_var.get()
        if difficulty_filter != "全部":
            data = [d for d in data if d.get("difficulty", "") == difficulty_filter]
        for idx, entry in enumerate(data, start=1):
            self.tree.insert("", "end", values=(idx, entry.get("name",""), entry.get("score",0),
                                                 entry.get("difficulty",""), entry.get("max_streak",0), entry.get("time","")))

    def clear_leaderboard(self):
        if messagebox.askyesno("确认", "确定要清空所有排行榜记录吗？"):
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump([], f)
            self.load_data()

class CollectionFrame(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        ttk.Label(self, text="❤️ 我的词语收藏", style="Title.TLabel").pack(pady=15)
        list_frame = ttk.Frame(self)
        list_frame.pack(fill="both", expand=True, padx=30, pady=10)
        self.listbox = tk.Listbox(list_frame, font=("微软雅黑", 12), height=15, selectmode=tk.SINGLE)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        btn_frame = ttk.Frame(self)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="查看详情", command=self.show_detail, width=15).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="移除选中", command=self.remove_selected, width=15).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="返回主菜单", command=lambda: controller.show_frame(WelcomeFrame), width=15).pack(side=tk.LEFT, padx=10)

    def on_show(self):
        self.refresh_list()

    def refresh_list(self):
        self.listbox.delete(0, tk.END)
        for idiom in self.controller.collection:
            self.listbox.insert(tk.END, idiom)

    def show_detail(self):
        selection = self.listbox.curselection()
        if not selection:
            messagebox.showinfo("提示", "请先选择一个词语")
            return
        idiom = self.listbox.get(selection[0])
        detail = self.controller.get_idiom_detail(idiom)
        if detail:
            msg = f"【{idiom}】\n拼音：{detail.get('pinyin','')}\n释义：{detail.get('explanation','')}\n出处：{detail.get('derivation','')}\n示例：{detail.get('example','')}"
        else:
            msg = f"【{idiom}】\n暂无详细释义。"
        messagebox.showinfo("详情", msg)

    def remove_selected(self):
        selection = self.listbox.curselection()
        if not selection:
            return
        idiom = self.listbox.get(selection[0])
        if self.controller.remove_from_collection(idiom):
            self.refresh_list()
            messagebox.showinfo("移除", f"已移除“{idiom}”")

if __name__ == "__main__":
    app = IdiomGame()
    app.mainloop()