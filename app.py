import os, re, secrets, json, requests
from datetime import datetime
from functools import wraps
from flask import Flask, request, redirect, url_for, session, flash, render_template_string, abort, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app=Flask(__name__)
app.secret_key=os.getenv('SECRET_KEY','CHANGE_ME_BEFORE_DEPLOY')
uri=os.getenv('DATABASE_URL','sqlite:///limon_bank.db')
if uri.startswith('postgres://'): uri=uri.replace('postgres://','postgresql://',1)
app.config.update(SQLALCHEMY_DATABASE_URI=uri,SQLALCHEMY_TRACK_MODIFICATIONS=False,MAX_CONTENT_LENGTH=8*1024*1024,UPLOAD_FOLDER=os.getenv('UPLOAD_FOLDER','uploads'))
os.makedirs(app.config['UPLOAD_FOLDER'],exist_ok=True)
db=SQLAlchemy(app)

class User(db.Model):
 id=db.Column(db.Integer,primary_key=True); login=db.Column(db.String(80),unique=True,nullable=False); full_name=db.Column(db.String(180),default=''); phone=db.Column(db.String(40),default=''); password_hash=db.Column(db.String(255),nullable=False); role=db.Column(db.String(20),default='customer')
class Offer(db.Model):
 id=db.Column(db.Integer,primary_key=True); kind=db.Column(db.String(20),nullable=False); audience=db.Column(db.String(20),nullable=False); name=db.Column(db.String(140),nullable=False); rate=db.Column(db.Float,nullable=False); min_amount=db.Column(db.Float,nullable=False); max_amount=db.Column(db.Float,nullable=False); term_months=db.Column(db.Integer,nullable=False); description=db.Column(db.Text,default=''); agreement_text=db.Column(db.Text,default=''); active=db.Column(db.Boolean,default=True)
class Application(db.Model):
 id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False); offer_id=db.Column(db.Integer,db.ForeignKey('offer.id'),nullable=False); amount=db.Column(db.Float,nullable=False); answers_json=db.Column(db.Text,default='{}'); status=db.Column(db.String(30),default='На проверке'); admin_note=db.Column(db.Text,default=''); created_at=db.Column(db.DateTime,default=datetime.utcnow); user=db.relationship('User'); offer=db.relationship('Offer')
class Banner(db.Model):
 id=db.Column(db.Integer,primary_key=True); image_name=db.Column(db.String(255),nullable=False); target_url=db.Column(db.String(500),nullable=False); title=db.Column(db.String(160),default=''); active=db.Column(db.Boolean,default=True); sort_order=db.Column(db.Integer,default=0)

STYLE='''<style>*{box-sizing:border-box}body{margin:0;background:#f5f6f8;color:#17202b;font:15px Arial,sans-serif}header{background:white;padding:18px max(18px,calc((100% - 1100px)/2));display:flex;justify-content:space-between;gap:15px;align-items:center;border-bottom:1px solid #eee;position:sticky;top:0}.brand{font-size:23px;font-weight:900}.brand b{color:#c6a900}nav a{margin-left:12px;color:#17202b;text-decoration:none;font-weight:bold}main{max-width:1100px;margin:28px auto;padding:0 16px}.hero{background:linear-gradient(110deg,#fff5a6,#f4d323);padding:34px;border-radius:22px}.card{background:white;padding:20px;border:1px solid #e9e9e9;border-radius:18px;margin:14px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}h1{font-size:32px}input,textarea,select{display:block;width:100%;padding:12px;margin:7px 0 14px;border:1px solid #d6d9df;border-radius:10px;font:inherit}button,.btn{background:#f4d323;color:#171717;padding:12px 17px;border:0;border-radius:11px;font-weight:bold;text-decoration:none;cursor:pointer}label{font-weight:bold}.muted{color:#697386}.notice{background:#fff4b2;padding:12px;border-radius:10px;margin:10px 0}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;border-bottom:1px solid #eee}.banner img{width:100%;max-height:240px;object-fit:cover;border-radius:16px}@media(max-width:650px){header{display:block}nav{margin-top:12px}nav a{margin:0 10px 0 0}h1{font-size:26px}} </style>'''

def page(body):
 nav='<a href="/">Главная</a><a href="/offers">Предложения</a>'
 if session.get('uid'): nav+='<a href="/my">Мои заявки</a><a href="/logout">Выйти</a>'
 else: nav+='<a href="/login">Войти</a>'
 if session.get('role')=='admin': nav+='<a href="/admin">Управление</a>'
 msgs=''.join(f'<div class="notice">{m}</div>' for m in __import__('flask').get_flashed_messages())
 return render_template_string('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Limon Bank</title>'+STYLE+'<header><div class="brand">🍋 LIMON <b>BANK</b></div><nav>'+nav+'</nav></header><main>'+msgs+body+'</main><footer style="text-align:center;color:#777;padding:25px">Демонстрационная система Республики Тайыр. Не является реальным банком.</footer></html>')
def logged(f):
 @wraps(f)
 def w(*a,**k):
  if not session.get('uid'): return redirect(url_for('login'))
  return f(*a,**k)
 return w
def admin(f):
 @wraps(f)
 def w(*a,**k):
  if session.get('role')!='admin': abort(403)
  return f(*a,**k)
 return w
def me(): return db.session.get(User,session.get('uid'))

@app.route('/')
def home():
 bs=Banner.query.filter_by(active=True).order_by(Banner.sort_order).all()
 banners=''.join(f'<a class="banner" href="{b.target_url}"><img src="/uploads/{b.image_name}" alt="{b.title}"></a>' for b in bs)
 return page('<section class="hero"><h1>Банк с простыми решениями</h1><p>Финансовые предложения в одном месте.</p><a class="btn" href="/offers">Посмотреть предложения</a></section>'+banners+'<div class="grid"><div class="card"><h2>Кредиты</h2><p class="muted">Выберите предложение и отправьте заявку.</p></div><div class="card"><h2>Депозиты</h2><p class="muted">Изучите доступные условия.</p></div></div>')
@app.route('/uploads/<path:name>')
def uploads(name): return send_from_directory(app.config['UPLOAD_FOLDER'],name)
@app.route('/register')
def register(): abort(404)
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  u=User.query.filter_by(login=request.form.get('login','').strip()).first()
  if u and check_password_hash(u.password_hash,request.form.get('password','')): session['pending_uid']=u.id; return redirect('/verify')
  flash('Неверный логин или пароль.')
 return page('<div class="card" style="max-width:440px;margin:auto"><h1>Вход</h1><form method="post"><label>Логин</label><input name="login" required><label>Пароль</label><input type="password" name="password" required><button>Продолжить</button></form></div>')
@app.route('/verify',methods=['GET','POST'])
def verify():
 if not session.get('pending_uid'): return redirect('/login')
 if request.method=='POST':
  u=db.session.get(User,session['pending_uid']); api=os.getenv('ETAiYR_VERIFY_URL',''); key=os.getenv('LIMON_BANK_API_KEY',''); code=re.sub(r'\D','',request.form.get('code',''))
  try:
   if api and key:
    r=requests.post(api,json={'login':u.login,'code':code},headers={'Authorization':'Bearer '+key},timeout=12)
    if r.ok and r.json().get('valid'):
     session['uid']=u.id; session['role']=u.role; session.pop('pending_uid',None); return redirect('/')
   flash('Код неверный или проверка eTaiyr не настроена.')
  except requests.RequestException: flash('eTaiyr временно недоступен.')
 return page('<div class="card" style="max-width:440px;margin:auto"><h1>Подтверждение eTaiyr</h1><p>Откройте раздел «Коды Limon Bank» в eTaiyr.</p><form method="post"><label>Шестизначный код</label><input name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required><button>Проверить</button></form></div>')
@app.route('/logout')
def logout(): session.clear(); return redirect('/')
@app.route('/offers')
def offers():
 items=Offer.query.filter_by(active=True).all()
 if not items: return page('<div class="card"><h1>Предложения</h1><p class="muted">Сейчас предложений нет.</p></div>')
 cards=''.join(f'<div class="card"><p class="muted">{ "Кредит" if x.kind=="credit" else "Депозит"} · {"Бизнес" if x.audience=="business" else "Личный"}</p><h2>{x.name}</h2><p>Ставка: <b>{x.rate:g}% годовых</b></p><p>Сумма: {x.min_amount:g}–{x.max_amount:g} ₸</p><p>Срок: {x.term_months} мес.</p><p>{x.description}</p><a class="btn" href="/apply/{x.id}">Выбрать</a></div>' for x in items)
 return page('<h1>Предложения</h1><div class="grid">'+cards+'</div>')
@app.route('/apply/<int:oid>',methods=['GET','POST'])
@logged
def apply(oid):
 o=Offer.query.filter_by(id=oid,active=True).first_or_404()
 if request.method=='POST':
  try: amount=float(request.form.get('amount','0'))
  except ValueError: amount=0
  if not o.min_amount<=amount<=o.max_amount: flash('Сумма вне допустимого диапазона.')
  elif o.agreement_text and request.form.get('agreement')!='yes': flash('Подтвердите соглашение.')
  else:
   code=re.sub(r'\D','',request.form.get('code','')); api=os.getenv('ETAiYR_VERIFY_URL',''); key=os.getenv('LIMON_BANK_API_KEY','')
   try:
    r=requests.post(api,json={'login':me().login,'code':code},headers={'Authorization':'Bearer '+key},timeout=12) if api and key else None
    if not r or not r.ok or not r.json().get('valid'): flash('Код eTaiyr не подтверждён. Заявка не отправлена.')
    else:
     answers={k:v for k,v in request.form.items() if k not in ('amount','agreement','code')}
     db.session.add(Application(user_id=me().id,offer_id=o.id,amount=amount,answers_json=json.dumps(answers,ensure_ascii=False))); db.session.commit(); flash('Заявка отправлена на проверку.'); return redirect('/my')
   except requests.RequestException: flash('Не удалось связаться с eTaiyr.')
 agreement=f'<div class="notice">{o.agreement_text}</div><label><input style="width:auto" type="checkbox" name="agreement" value="yes" required> Согласен с соглашением</label>' if o.agreement_text else ''
 body=f'<div class="card"><h1>{o.name}</h1><p>{o.description}</p><p>{o.rate:g}% годовых · {o.term_months} месяцев</p><form method="post"><label>ФИО</label><input name="full_name" value="{me().full_name}" required><label>Номер телефона</label><input name="phone" value="{me().phone}" required><label>Сумма, ₸</label><input type="number" name="amount" min="{o.min_amount}" max="{o.max_amount}" required><label>Срок кредита</label><input value="{o.term_months}" disabled><label>Цель кредита</label><textarea name="purpose"></textarea><label>Место работы / наименование бизнеса</label><input name="workplace">{agreement}<label>Код из eTaiyr</label><input name="code" inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6" required><button>Подтвердить и отправить</button></form></div>'
 return page(body)
@app.route('/my')
@logged
def my():
 rows=Application.query.filter_by(user_id=session['uid']).order_by(Application.created_at.desc()).all(); tr=''.join(f'<tr><td>{a.offer.name}</td><td>{a.amount:g} ₸</td><td>{a.status}</td><td>{a.created_at:%d.%m.%Y}</td></tr>' for a in rows)
 return page('<div class="card"><h1>Мои заявки</h1><table><tr><th>Предложение</th><th>Сумма</th><th>Статус</th><th>Дата</th></tr>'+tr+'</table></div>')
@app.route('/admin')
@admin
def admin_home():
 offers=Offer.query.all(); apps=Application.query.order_by(Application.created_at.desc()).all()
 ot=''.join(f'<tr><td>{o.name}</td><td>{o.kind}</td><td>{o.audience}</td><td>{o.rate}%</td></tr>' for o in offers)
 at=''.join(f'<tr><td>{a.id}</td><td>{a.user.full_name or a.user.login}</td><td>{a.offer.name}</td><td>{a.amount:g} ₸</td><td>{a.status}</td><td><form method="post" action="/admin/app/{a.id}"><select name="status"><option>На проверке</option><option>Одобрена</option><option>Отклонена</option></select><input name="note" placeholder="Причина"><button>Сохранить</button></form></td></tr>' for a in apps)
 body=f'''<h1>Панель управления</h1><div class="grid"><div class="card"><h2>Новое предложение</h2><form method="post" action="/admin/offer"><label>Тип</label><select name="kind"><option value="credit">Кредит</option><option value="deposit">Депозит</option></select><label>Для кого</label><select name="audience"><option value="personal">Граждане</option><option value="business">Бизнес</option></select><label>Название</label><input name="name" required><label>Ставка % годовых</label><input type="number" step="0.01" name="rate" required><label>Минимальная сумма</label><input type="number" name="min_amount" required><label>Максимальная сумма</label><input type="number" name="max_amount" required><label>Срок, месяцев</label><input type="number" name="term_months" min="1" required><label>Описание</label><textarea name="description"></textarea><label>Соглашение</label><textarea name="agreement_text"></textarea><button>Создать</button></form></div><div class="card"><h2>Рекламный баннер</h2><form method="post" action="/admin/banner" enctype="multipart/form-data"><label>Фото</label><input type="file" name="image" accept="image/png,image/jpeg,image/webp" required><label>Внутренняя ссылка</label><input name="target_url" placeholder="/offers" required><label>Заголовок</label><input name="title"><button>Добавить</button></form></div></div><h2>Предложения</h2><div class="card"><table><tr><th>Название</th><th>Тип</th><th>Аудитория</th><th>Ставка</th></tr>{ot}</table></div><h2>Заявки</h2><div class="card"><table><tr><th>ID</th><th>Клиент</th><th>Предложение</th><th>Сумма</th><th>Статус</th><th>Решение</th></tr>{at}</table></div>'''
 return page(body)
@app.route('/admin/offer',methods=['POST'])
@admin
def create_offer():
 try:
  o=Offer(kind=request.form['kind'],audience=request.form['audience'],name=request.form['name'].strip(),rate=float(request.form['rate']),min_amount=float(request.form['min_amount']),max_amount=float(request.form['max_amount']),term_months=int(request.form['term_months']),description=request.form.get('description',''),agreement_text=request.form.get('agreement_text',''))
  if o.rate<0 or o.min_amount<=0 or o.max_amount<o.min_amount or o.term_months<1: raise ValueError()
  db.session.add(o); db.session.commit(); flash('Предложение создано.')
 except Exception: db.session.rollback(); flash('Проверьте поля предложения.')
 return redirect('/admin')
@app.route('/admin/app/<int:aid>',methods=['POST'])
@admin
def decision(aid):
 a=Application.query.get_or_404(aid); s=request.form.get('status')
 if s not in ('На проверке','Одобрена','Отклонена'): abort(400)
 a.status=s; a.admin_note=request.form.get('note',''); db.session.commit(); flash('Статус обновлён. Денежное зачисление пока не подключено.'); return redirect('/admin')
@app.route('/admin/banner',methods=['POST'])
@admin
def add_banner():
 f=request.files.get('image'); target=request.form.get('target_url','')
 if not f or not target.startswith('/') or target.startswith('//'): flash('Нужны фото и внутренняя ссылка.'); return redirect('/admin')
 ext=os.path.splitext(secure_filename(f.filename))[1].lower()
 if ext not in ('.png','.jpg','.jpeg','.webp'): flash('Формат PNG, JPG или WEBP.'); return redirect('/admin')
 name=secrets.token_hex(12)+ext; f.save(os.path.join(app.config['UPLOAD_FOLDER'],name)); db.session.add(Banner(image_name=name,target_url=target,title=request.form.get('title',''))); db.session.commit(); flash('Баннер добавлен.'); return redirect('/admin')
@app.route('/setup',methods=['GET','POST'])
def setup():
 token=os.getenv('BOOTSTRAP_TOKEN','')
 if not token or User.query.filter_by(role='admin').first(): abort(404)
 if request.method=='POST':
  if request.form.get('token')!=token: abort(403)
  login=request.form.get('login','').strip(); password=request.form.get('password','')
  if len(login)<3 or len(password)<12: flash('Логин минимум 3 символа, пароль минимум 12.')
  else:
   db.session.add(User(login=login,full_name='Главный администратор',password_hash=generate_password_hash(password),role='admin')); db.session.commit(); flash('Администратор создан. Удалите BOOTSTRAP_TOKEN из Render.'); return redirect('/login')
 return page('<div class="card"><h1>Первичная настройка</h1><form method="post"><label>Временный токен</label><input name="token" required><label>Логин администратора</label><input name="login" required><label>Пароль от 12 символов</label><input type="password" name="password" required><button>Создать администратора</button></form></div>')
with app.app_context(): db.create_all()
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.getenv('PORT','5000')))
