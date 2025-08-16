# samurai_duel_fullscreen.py
# Samurai Duel - Fullscreen build (Pygame)
# Double-click run_fullscreen.bat to play on Windows.
import math, random, sys, time
import pygame

WIDTH, HEIGHT = 1280, 720  # ignored in fullscreen
FPS = 60

# --- Settings ---
TWO_PLAYER = False      # Set True for 1P vs 2P (local). False for 1P vs CPU.
ROUND_TIME = 60         # seconds
BEST_OF = 3             # first to 2 wins
SHOW_HITBOXES = False   # toggle to visualize

pygame.init()
pygame.mixer.init()

# Fullscreen display
screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
WIDTH, HEIGHT = screen.get_size()
pygame.display.set_caption("Samurai Duel (Fullscreen)")
clock = pygame.time.Clock()

# Colors
WHITE=(240,240,240); BLACK=(20,20,20); GRAY=(120,120,120)
RED=(220,60,60); GREEN=(40,180,90); BLUE=(70,120,230); GOLD=(230,200,80)
SAND=(210,190,150); SKY=(145,180,210); BLOOD=(180,10,35)

# Simple tone generator for SFX
def tone(freq, ms=100, vol=0.35):
    import math
    sr=22050; n=int(sr*ms/1000)
    buf = bytearray()
    for i in range(n):
        t = i/sr
        val = int(127*math.sin(2*math.pi*freq*t)*vol)
        buf += (val+128).to_bytes(1, 'little', signed=False)
    snd = pygame.mixer.Sound(buffer=bytes(buf))
    snd.set_volume(vol)
    return snd

SND_LIGHT = tone(900,60,0.35)
SND_HEAVY = tone(500,100,0.4)
SND_BLOCK = tone(300,80,0.35)
SND_HIT   = tone(150,90,0.5)
SND_KO    = tone(200,500,0.5)
SND_START = tone(700,240,0.45)

GROUND_Y = int(HEIGHT*0.82)
GRAVITY = 1800
FRICTION = 0.86
WALK_SPEED = 300
DASH_SPEED = 560
JUMP_SPEED = -720

ATTACKS = {
    "light": {"startup": 6, "active": 6, "recovery": 10, "damage": 8, "knock": 240, "chip": 2, "push": 80},
    "heavy": {"startup": 12,"active": 10,"recovery": 18, "damage": 16,"knock": 380,"chip": 4, "push": 120},
}

def clamp(v,a,b): return max(a,min(b,v))

class Fighter:
    def __init__(self, name, x, facing, color_main, cpu=False):
        self.name=name
        self.pos=pygame.Vector2(x, GROUND_Y)
        self.vel=pygame.Vector2(0,0)
        self.facing = facing  # 1 right, -1 left
        self.color_main=color_main
        self.width=max(48, int(WIDTH*0.045)); self.height=max(120, int(HEIGHT*0.2))
        self.on_ground=True
        self.state="idle"
        self.state_timer=0
        self.hp=100
        self.round_wins=0
        self.attack_kind=None
        self.attack_timer=0
        self.blocking=False
        self.cpu=cpu
        self.stun=0
        self.crouching=False
        self.push_cool=0

    def rect(self):
        return pygame.Rect(int(self.pos.x - self.width/2), int(self.pos.y - self.height), self.width, self.height)

    def hurtbox(self):
        r = self.rect()
        if self.crouching:
            r = pygame.Rect(r.x, r.y+30, r.w, r.h-30)
        return r

    def attack_hitbox(self):
        if self.state!="attack": return None
        start = ATTACKS[self.attack_kind]["startup"]
        end   = start + ATTACKS[self.attack_kind]["active"]
        if not (start <= self.attack_timer < end): return None
        reach = 58 if self.attack_kind=="light" else 72
        hx = self.rect().centerx + self.facing*reach
        hy = self.rect().centery-18 if self.attack_kind=="light" else self.rect().centery-6
        size = (46, 26) if self.attack_kind=="light" else (58, 34)
        return pygame.Rect(int(hx - size[0]/2), int(hy - size[1]/2), size[0], size[1])

    def input_player1(self, keys):
        move = 0
        if keys[pygame.K_a]: move -= 1
        if keys[pygame.K_d]: move += 1
        jump = keys[pygame.K_w]
        crouch = keys[pygame.K_s]
        block = keys[pygame.K_l]
        dash = keys[pygame.K_LSHIFT]
        atk_light = keys[pygame.K_j]
        atk_heavy = keys[pygame.K_k]
        return move,jump,crouch,block,dash,atk_light,atk_heavy

    def input_player2(self, keys):
        move = 0
        if keys[pygame.K_LEFT]: move -= 1
        if keys[pygame.K_RIGHT]: move += 1
        jump = keys[pygame.K_UP]
        crouch = keys[pygame.K_DOWN]
        block = keys[pygame.K_KP3]
        dash = keys[pygame.K_RSHIFT]
        atk_light = keys[pygame.K_KP1]
        atk_heavy = keys[pygame.K_KP2]
        return move,jump,crouch,block,dash,atk_light,atk_heavy

    def ai_inputs(self, opponent):
        dist = abs(opponent.rect().centerx - self.rect().centerx)
        move = 0
        if dist > 140:
            move = 1 if opponent.rect().centerx > self.rect().centerx else -1
        elif dist < 90:
            move = -1 if opponent.rect().centerx > self.rect().centerx else 1
        jump = 1 if (random.random()<0.005 and self.on_ground) else 0
        crouch = 1 if (random.random()<0.01 and dist>160) else 0
        block = 1 if random.random()<0.2 else 0
        dash = 1 if (random.random()<0.02 and self.on_ground) else 0
        atk_light = 1 if (dist<150 and random.random()<0.07) else 0
        atk_heavy = 1 if (dist<160 and random.random()<0.045) else 0
        return move,jump,crouch,block,dash,atk_light,atk_heavy

    def start_attack(self, kind):
        if self.state in ("attack","recover","hitstun"): return
        self.state="attack"; self.attack_kind=kind
        self.attack_timer=0; self.state_timer=0
        (SND_LIGHT if kind=="light" else SND_HEAVY).play()

    def apply_damage(self, dmg, dir_knock, chip=False):
        if self.hp<=0: return
        self.hp = clamp(self.hp - dmg, 0, 100)
        if not chip:
            self.state="hitstun"
            self.stun = 14 if dmg<12 else 22
            self.vel.x = dir_knock
            self.vel.y = -160 if random.random()<0.15 else self.vel.y
            SND_HIT.play()
        else:
            SND_BLOCK.play()

    def update(self, dt, keys, opponent, p2=False):
        self.facing = 1 if opponent.rect().centerx > self.rect().centerx else -1
        self.push_cool = max(0, self.push_cool - dt)

        if self.cpu and not TWO_PLAYER:
            move,jump,crouch,block,dash,atk_light,atk_heavy = self.ai_inputs(opponent)
        else:
            move,jump,crouch,block,dash,atk_light,atk_heavy = (self.input_player2(keys) if p2 else self.input_player1(keys))

        actionable = self.state not in ("attack","recover","hitstun")
        self.blocking = bool(block) and actionable
        self.crouching = bool(crouch) and actionable

        if actionable:
            if dash and self.on_ground:
                self.state="dash"; self.state_timer=0
                self.vel.x = self.facing * DASH_SPEED
            else:
                self.vel.x += move * (WALK_SPEED - abs(self.vel.x))*0.12
                if self.on_ground and move==0: self.vel.x *= 0.86

            if jump and self.on_ground and not self.crouching:
                self.vel.y = -720; self.on_ground=False; self.state="jump"
            elif self.on_ground and abs(self.vel.x)>28 and not self.crouching:
                self.state="walk"
            elif self.on_ground and self.crouching:
                self.state="crouch"
            elif self.on_ground:
                self.state="idle"

        if actionable and self.on_ground:
            if atk_heavy: self.start_attack("heavy")
            elif atk_light: self.start_attack("light")

        self.state_timer += dt
        if self.state=="dash" and self.state_timer>0.18: self.state="idle"
        if self.state=="hitstun":
            self.stun -= 60*dt
            if self.stun<=0: self.state="idle"

        if self.state=="attack":
            self.attack_timer += 60*dt
            total = sum(ATTACKS[self.attack_kind][k] for k in ("startup","active","recovery"))
            if self.attack_timer >= total:
                self.state="recover"; self.attack_kind=None; self.attack_timer=0
        elif self.state=="recover":
            self.state_timer += 60*dt
            if self.state_timer >= 8: self.state="idle"

        if not self.on_ground: self.vel.y += GRAVITY*dt
        self.pos += self.vel*dt

        if self.pos.y >= GROUND_Y:
            self.pos.y = GROUND_Y; self.vel.y = 0; self.on_ground = True
            if self.state=="jump": self.state="idle"

        left_bound = 70; right_bound = WIDTH-70
        cx = clamp(self.rect().centerx, left_bound, right_bound)
        self.pos.x += (cx - self.rect().centerx)

        if not self.on_ground: self.vel.x *= 0.995

        overlap = self.rect().clip(opponent.rect())
        if overlap.width>0 and overlap.height>0 and self.push_cool<=0:
            push = overlap.width/2 + 1
            if self.rect().centerx < opponent.rect().centerx:
                self.pos.x -= push; opponent.pos.x += push
            else:
                self.pos.x += push; opponent.pos.x -= push
            self.push_cool = 0.02; opponent.push_cool=0.02

    def draw(self, surf):
        r = self.rect()
        pygame.draw.rect(surf, self.color_main, (r.x+6, r.bottom-28, r.w-12, 22), border_radius=6)
        pygame.draw.rect(surf, self.color_main, (r.x+6, r.y+30, r.w-12, 56), border_radius=10)
        pygame.draw.rect(surf, (30,30,30), (r.x+4, r.y+36, r.w-8, 14), border_radius=6)
        pygame.draw.circle(surf, (230,220,200), (r.centerx, r.y+18), 14)
        pygame.draw.polygon(surf, GOLD, [(r.centerx-18, r.y+10),(r.centerx, r.y-8),(r.centerx+18, r.y+10)])
        sword_len = 46
        hand_y = r.y+50
        x1 = r.centerx + self.facing*18
        x2 = x1 + self.facing*sword_len
        pygame.draw.line(surf, (200,200,200), (x1,hand_y), (x2, hand_y-6), 4)
        if self.blocking:
            pygame.draw.rect(surf, BLUE, r, 3, border_radius=8)

def draw_stage(surf, t):
    surf.fill(SKY)
    for i in range(7):
        base_y = int(HEIGHT*0.7)
        w = 220 + i*30
        x = (i*170 + int(t*10)) % (WIDTH+260) - 260
        col = (90+i*10, 110+i*8, 140+i*5)
        points = [(x, base_y),(x+w*0.25, base_y-80-10*i),(x+w*0.55, base_y-30-8*i),(x+w, base_y)]
        pygame.draw.polygon(surf, col, points)
    pygame.draw.rect(surf, SAND, (0, GROUND_Y, WIDTH, HEIGHT-GROUND_Y))
    for gx in range(120, WIDTH, 280):
        pygame.draw.rect(surf, (140,40,40), (gx, GROUND_Y-120, 10, 120))
        pygame.draw.rect(surf, (140,40,40), (gx+80, GROUND_Y-120, 10, 120))
        pygame.draw.rect(surf, (120,20,20), (gx-10, GROUND_Y-130, 110, 18))

def draw_ui(surf, p1, p2, round_time, round_num):
    font = pygame.font.SysFont(None, 28)
    big  = pygame.font.SysFont(None, 44)
    def bar(x,y,w,h,ratio,col_fg, name, wins):
        pygame.draw.rect(surf, BLACK, (x,y,w,h), 2, border_radius=8)
        inner = max(0, int((w-4)*ratio))
        pygame.draw.rect(surf, col_fg, (x+2,y+2, inner, h-4), border_radius=6)
        label = f"{name}  {'●'*wins}"
        surf.blit(font.render(label, True, WHITE), (x+6, y-26))
    bar(int(WIDTH*0.05), 40, int(WIDTH*0.35), 28, p1.hp/100.0, GREEN, "Ronin", p1.round_wins)
    bar(WIDTH-int(WIDTH*0.40), 40, int(WIDTH*0.35), 28, p2.hp/100.0, GREEN, "Shogun" if p2.cpu else "Duelist", p2.round_wins)
    timer_text = big.render(f"{int(round_time)}", True, WHITE)
    surf.blit(timer_text, (WIDTH//2 - timer_text.get_width()//2, 36))
    surf.blit(font.render(f"Round {round_num}", True, WHITE), (WIDTH//2-50, 10))

def resolve_hits(p1, p2):
    for atk_owner, def_owner in ((p1,p2),(p2,p1)):
        hb = atk_owner.attack_hitbox()
        if not hb: continue
        if hb.colliderect(def_owner.hurtbox()) and def_owner.state!="hitstun":
            data = ATTACKS[atk_owner.attack_kind]
            blocked = def_owner.blocking and def_owner.on_ground
            if blocked:
                chip = data["chip"]
                def_owner.apply_damage(chip, 0, chip=True)
                def_owner.pos.x -= atk_owner.facing * data["push"] * 0.03
                atk_owner.pos.x += atk_owner.facing * data["push"] * 0.02
            else:
                def_owner.apply_damage(data["damage"], atk_owner.facing*data["knock"]*0.04)
            atk_owner.attack_timer += 1.5

def main():
    p1 = Fighter("Ronin", int(WIDTH*0.26), 1, (60,60,80), cpu=False)
    p2 = Fighter("Shogun", int(WIDTH*0.74), -1, (80,40,40), cpu=not TWO_PLAYER)

    round_time = float(ROUND_TIME)
    round_num = 1
    state = "ready"
    msg_timer = 0.0
    SND_START.play()

    while True:
        dt = clock.tick(FPS)/1000.0
        for event in pygame.event.get():
            if event.type==pygame.QUIT:
                pygame.quit(); sys.exit()
            if event.type==pygame.KEYDOWN:
                if event.key==pygame.K_ESCAPE:
                    # ESC to quit from fullscreen if held with Shift, otherwise pause
                    keys = pygame.key.get_pressed()
                    if keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]:
                        pygame.quit(); sys.exit()
                    state = "pause" if state!="pause" else "fight"
                if event.key==pygame.K_r:
                    p1 = Fighter("Ronin", int(WIDTH*0.26), 1, (60,60,80), cpu=False)
                    p2 = Fighter("Shogun", int(WIDTH*0.74), -1, (80,40,40), cpu=not TWO_PLAYER)
                    round_time=float(ROUND_TIME); p1.round_wins=p2.round_wins=0; round_num=1
                    state="ready"; msg_timer=0; SND_START.play()

        keys = pygame.key.get_pressed()

        if state=="pause":
            draw_stage(screen, pygame.time.get_ticks()/1000.0)
            p1.draw(screen); p2.draw(screen)
            draw_ui(screen, p1, p2, round_time, round_num)
            font = pygame.font.SysFont(None, 44)
            txt = font.render("Paused - Press ESC to resume | Shift+ESC to Quit", True, WHITE)
            screen.blit(txt, (WIDTH//2 - txt.get_width()//2, int(HEIGHT*0.3)))
            pygame.display.flip()
            continue

        if state=="ready":
            msg_timer += dt
            if msg_timer>0.9:
                state="fight"; msg_timer=0
        elif state=="fight":
            round_time -= dt
            if round_time<=0:
                if p1.hp>p2.hp: p1.hp=0
                elif p2.hp>p1.hp: p2.hp=0
                else: p1.hp=p2.hp=0

            p1.update(dt, keys, opponent=p2, p2=False)
            p2.update(dt, keys, opponent=p1, p2=True)
            resolve_hits(p1,p2)

            ko = None
            if p1.hp<=0 and p2.hp<=0: ko="double"
            elif p1.hp<=0: ko="p2"
            elif p2.hp<=0: ko="p1"
            if ko:
                SND_KO.play()
                state="ko"; msg_timer=0
        elif state=="ko":
            msg_timer += dt
            if msg_timer>1.2:
                if p1.hp<=0 and p2.hp<=0:
                    pass
                elif p1.hp<=0:
                    p2.round_wins += 1
                elif p2.hp<=0:
                    p1.round_wins += 1
                if p1.round_wins >= 2 or p2.round_wins >= 2:
                    state="match_over"; msg_timer=0
                else:
                    p1.hp=p2.hp=100
                    p1.pos.update(int(WIDTH*0.26),GROUND_Y); p2.pos.update(int(WIDTH*0.74),GROUND_Y)
                    p1.vel.update(0,0); p2.vel.update(0,0)
                    p1.state=p2.state="idle"
                    round_time=float(ROUND_TIME)
                    round_num += 1
                    state="ready"; msg_timer=0; SND_START.play()
        elif state=="match_over":
            pass

        draw_stage(screen, pygame.time.get_ticks()/1000.0)
        if p1.hp<20 or p2.hp<20:
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((BLOOD[0], BLOOD[1], BLOOD[2], 40))
            screen.blit(overlay, (0,0))
        p1.draw(screen); p2.draw(screen)
        draw_ui(screen, p1, p2, round_time, round_num)

        font = pygame.font.SysFont(None, 54)
        if state=="ready":
            txt = font.render("Ready...", True, WHITE)
            screen.blit(txt, (WIDTH//2 - txt.get_width()//2, int(HEIGHT*0.18)))
        if state=="ko":
            t = "Double KO!" if (p1.hp<=0 and p2.hp<=0) else ("KO! Ronin wins" if p2.hp<=0 else "KO! Shogun wins")
            txt = font.render(t, True, WHITE)
            screen.blit(txt, (WIDTH//2 - txt.get_width()//2, int(HEIGHT*0.18)))
        if state=="match_over":
            winner = "Ronin" if p1.round_wins>p2.round_wins else "Shogun"
            t = f"{winner} wins the match!  (Press R to restart)"
            txt = font.render(t, True, WHITE)
            screen.blit(txt, (WIDTH//2 - txt.get_width()//2, int(HEIGHT*0.18)))
        pygame.display.flip()

if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print("Error:", e)
        pygame.quit()
        raise
