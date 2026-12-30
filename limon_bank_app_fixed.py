import os, re, json, secrets, requests, math, hashlib, calendar
from datetime import datetime, date
from functools import wraps
from flask import Flask, request, redirect, url_for, session, flash, render_template_string, abort, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_, inspect, text
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'CHANGE_THIS_SECRET_BEFORE_DEPLOY')
uri = os.getenv('DATABASE_URL', 'sqlite:///limon_bank.db')
if uri.startswith('postgres://'): uri = uri.replace('postgres://', 'postgresql://', 1)
app.config.update(SQLALCHEMY_DATABASE_URI=uri, SQLALCHEMY_TRACK_MODIFICATIONS=False,
                  MAX_CONTENT_LENGTH=8*1024*1024, UPLOAD_FOLDER=os.getenv('UPLOAD_FOLDER','uploads'),
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE','true').lower()=='true')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
db = SQLAlchemy(app)

class User(db.Model):
    id=db.Column(db.Integer,primary_key=True); login=db.Column(db.String(80),unique=True,nullable=False)
    full_name=db.Column(db.String(160),default=''); role=db.Column(db.String(20),default='customer')
    is_main=db.Column(db.Boolean,default=False); active=db.Column(db.Boolean,default=True)
    permissions_json=db.Column(db.Text,default='[]'); created_at=db.Column(db.DateTime,default=datetime.utcnow)
    etaiyr_login=db.Column(db.String(80),nullable=False,default='')
    password_hash=db.Column(db.String(255),nullable=False,default='')
    accounts=db.relationship('Account',backref='owner',lazy=True)
class Account(db.Model):
    id=db.Column(db.Integer,primary_key=True); number=db.Column(db.String(12),unique=True,nullable=False)
    user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False); title=db.Column(db.String(100),default='Личный счёт')
    kind=db.Column(db.String(20),default='personal'); balance=db.Column(db.Integer,default=0)
    frozen=db.Column(db.Boolean,default=False); business_name=db.Column(db.String(160),default=''); tax_rate=db.Column(db.Float,default=0)
    created_at=db.Column(db.DateTime,default=datetime.utcnow)
class Transaction(db.Model):
    id=db.Column(db.Integer,primary_key=True); from_account=db.Column(db.String(12),default=''); to_account=db.Column(db.String(12),default='')
    amount=db.Column(db.Integer,nullable=False); fee=db.Column(db.Integer,default=0); kind=db.Column(db.String(40),default='Перевод')
    status=db.Column(db.String(30),default='Выполнен'); note=db.Column(db.String(500),default=''); created_at=db.Column(db.DateTime,default=datetime.utcnow)
class Offer(db.Model):
    id=db.Column(db.Integer,primary_key=True); kind=db.Column(db.String(20),nullable=False); audience=db.Column(db.String(20),nullable=False)
    name=db.Column(db.String(160),nullable=False); rate=db.Column(db.Float,default=0); min_amount=db.Column(db.Integer,default=1)
    max_amount=db.Column(db.Integer,default=1000000); term_months=db.Column(db.Integer,default=12)
    description=db.Column(db.Text,default=''); agreement=db.Column(db.Text,default=''); questions_json=db.Column(db.Text,default='[]')
    active=db.Column(db.Boolean,default=True); created_at=db.Column(db.DateTime,default=datetime.utcnow)
class Application(db.Model):
    id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False)
    offer_id=db.Column(db.Integer,db.ForeignKey('offer.id'),nullable=False); account_id=db.Column(db.Integer,db.ForeignKey('account.id'),nullable=True)
    amount=db.Column(db.Integer,nullable=False); answers_json=db.Column(db.Text,default='{}'); agreement_version=db.Column(db.String(64),default='')
    status=db.Column(db.String(30),default='На проверке'); reason=db.Column(db.String(500),default='')
    created_at=db.Column(db.DateTime,default=datetime.utcnow); reviewed_at=db.Column(db.DateTime)
    user=db.relationship('User'); offer=db.relationship('Offer'); account=db.relationship('Account')
class Loan(db.Model):
    id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False)
    account_id=db.Column(db.Integer,db.ForeignKey('account.id'),nullable=False); application_id=db.Column(db.Integer,db.ForeignKey('application.id'),nullable=False)
    principal=db.Column(db.Integer,nullable=False); annual_rate=db.Column(db.Float,default=0); term_months=db.Column(db.Integer,nullable=False)
    monthly_payment=db.Column(db.Integer,nullable=False); remaining_balance=db.Column(db.Integer,nullable=False)
    status=db.Column(db.String(20),default='Активен'); created_at=db.Column(db.DateTime,default=datetime.utcnow)
    user=db.relationship('User'); account=db.relationship('Account')
class Deposit(db.Model):
    id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False)
    account_id=db.Column(db.Integer,db.ForeignKey('account.id'),nullable=False); application_id=db.Column(db.Integer,db.ForeignKey('application.id'),nullable=False)
    principal=db.Column(db.Integer,nullable=False); annual_rate=db.Column(db.Float,default=0); term_months=db.Column(db.Integer,nullable=False)
    accrued_interest=db.Column(db.Float,default=0); start_date=db.Column(db.Date,default=date.today); last_interest_date=db.Column(db.Date,default=date.today)
    status=db.Column(db.String(20),default='Активен'); user=db.relationship('User'); account=db.relationship('Account')
class BillingRecord(db.Model):
    id=db.Column(db.Integer,primary_key=True); account_id=db.Column(db.Integer,db.ForeignKey('account.id'),nullable=False)
    billing_month=db.Column(db.String(7),nullable=False); amount=db.Column(db.Integer,nullable=False); paid=db.Column(db.Boolean,default=False)
    created_at=db.Column(db.DateTime,default=datetime.utcnow); account=db.relationship('Account')
    __table_args__=(db.UniqueConstraint('account_id','billing_month',name='uq_monthly_account_fee'),)
class Banner(db.Model):
    id=db.Column(db.Integer,primary_key=True); image_name=db.Column(db.String(255),nullable=False); title=db.Column(db.String(160),default='')
    target_url=db.Column(db.String(300),default='/offers'); active=db.Column(db.Boolean,default=True); sort_order=db.Column(db.Integer,default=0)
class Setting(db.Model):
    key=db.Column(db.String(80),primary_key=True); value=db.Column(db.String(500),default='')

DEFAULT_QUESTIONS = [
 {'key':'full_name','label':'ФИО','type':'text','required':True},
 {'key':'phone','label':'Номер телефона','type':'text','required':True},
 {'key':'purpose','label':'Цель кредита / депозита','type':'long','required':True},
 {'key':'workplace','label':'Место работы / наименование бизнеса','type':'text','required':False}
]
STYLE='''<style>
*{box-sizing:border-box}body{margin:0;background:#f6f7f8;color:#18212b;font:15px Inter,Arial,sans-serif}header{background:#fff;border-bottom:1px solid #ececec;position:sticky;top:0;z-index:3;padding:16px max(18px,calc((100% - 1180px)/2));display:flex;align-items:center;justify-content:space-between;gap:16px}.brand{font-size:23px;font-weight:900;letter-spacing:-1px}.brand b{color:#d7b900}nav{display:flex;flex-wrap:wrap;gap:13px}nav a{color:#28313c;text-decoration:none;font-weight:650;font-size:13px}main{max-width:1180px;margin:28px auto;padding:0 18px}.hero{background:linear-gradient(115deg,#fff6a8,#f5d52e);padding:36px;border-radius:25px;box-shadow:0 12px 30px #e9d24b33}.hero h1{font-size:clamp(28px,4vw,42px);margin:0 0 8px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:15px}.card{background:white;border:1px solid #eceff1;border-radius:19px;padding:21px;margin:14px 0;box-shadow:0 5px 18px #1c263008}.tile{padding:16px;border-radius:15px;background:#fafafa;margin:10px 0}h1{font-size:30px}h2{font-size:19px}p{line-height:1.55}.muted,small{color:#76818c}.btn,button{display:inline-block;background:#f0d323;color:#171717;padding:12px 17px;border:0;border-radius:12px;font-weight:750;text-decoration:none;cursor:pointer;font-size:14px}button.dark{background:#202a35;color:white}input,select,textarea{display:block;width:100%;padding:12px 13px;margin:7px 0 14px;border:1px solid #dce1e5;border-radius:11px;background:#fff;font:inherit}textarea{min-height:90px}label{font-weight:700;font-size:13px}.notice{background:#fff7c7;padding:13px;border-radius:12px;margin:12px 0}.danger{background:#ffe9e7;color:#9b3026}.ok{background:#e9f8ed;color:#206a39}.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;min-width:600px}th,td{text-align:left;padding:12px;border-bottom:1px solid #edf0f2;font-size:13px;vertical-align:top}.banner img{width:100%;max-height:250px;object-fit:cover;border-radius:18px}.pill{display:inline-block;background:#f1f2f3;border-radius:20px;padding:5px 9px;font-size:12px}.balance{font-size:30px;font-weight:850;letter-spacing:-1px}.actions{display:flex;gap:8px;flex-wrap:wrap}@media(max-width:650px){header{display:block}nav{margin-top:12px}main{margin:16px auto}.hero{padding:25px}.card{padding:17px}h1{font-size:25px}}
</style>'''

def setting(key, default=''):
    x=db.session.get(Setting,key); return x.value if x else default
def set_setting(key,value):
    x=db.session.get(Setting,key)
    if not x: x=Setting(key=key); db.session.add(x)
    x.value=str(value)
def me(): return db.session.get(User,session.get('uid')) if session.get('uid') else None
def has_permission(name):
    u=me()
    if not u or u.role!='admin': return False
    if u.is_main: return True
    try: return name in json.loads(u.permissions_json or '[]')
    except Exception: return False
def login_required(fn):
    @wraps(fn)
    def w(*a,**k):
        if not me(): return redirect(url_for('login'))
        return fn(*a,**k)
    return w
def permission(name):
    def deco(fn):
        @wraps(fn)
        def w(*a,**k):
            if not has_permission(name): abort(403)
            return fn(*a,**k)
        return w
    return deco
def page(content, **ctx):
    u=me(); links=['<a href="/">Главная</a>','<a href="/offers">Кредиты и депозиты</a>']
    if u:
        links += ['<a href="/accounts">Мои счета</a>','<a href="/transfer">Переводы</a>','<a href="/my-applications">Заявки</a>','<a href="/products">Мои продукты</a>','<a class="btn" href="/logout">Выйти</a>']
    else:
        links.append('<a class="btn" href="/login">Войти</a>')
    if u and u.role=='admin': links.append('<a href="/admin">Админ-панель</a>')
    messages=''.join(f'<div class="notice">{m}</div>' for m in __import__('flask').get_flashed_messages())
    return render_template_string('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Limon Bank</title>'+STYLE+'<header><div class="brand">🍋 LIMON <b>BANK</b></div><nav>'+''.join(links)+'</nav></header><main>'+messages+content+'</main><footer style="text-align:center;color:#89919a;padding:25px">Демонстрационный проект Республики Тайыр. Не является реальным банком.</footer></html>', **ctx)
def new_account_number():
    for _ in range(30):
        n=''.join(str(secrets.randbelow(10)) for _ in range(12))
        if not Account.query.filter_by(number=n).first(): return n
    raise RuntimeError('Не удалось создать номер счёта')
def get_fee(amount): return math.ceil(amount*0.02) if amount>=5000 else 0
def commission_account():
    main=User.query.filter_by(is_main=True).first()
    if not main: return None
    a=Account.query.filter_by(user_id=main.id,kind='commission').first()
    if not a:
        a=Account(number=new_account_number(),user_id=main.id,title='Счёт комиссий',kind='commission',balance=0); db.session.add(a); db.session.flush()
    return a
def verify_code(login_name, code):
    api=os.getenv('ETAiYR_VERIFY_URL','https://etaiyr.onrender.com/api/limon-bank/verify'); key=os.getenv('LIMON_BANK_API_KEY','')
    if not key or len(key)<32: return None, 'Интеграция eTaiyr не настроена: проверьте LIMON_BANK_API_KEY.'
    try:
        r=requests.post(api,json={'login':login_name,'code':code},headers={'Authorization':'Bearer '+key},timeout=15)
        data=r.json() if r.headers.get('content-type','').startswith('application/json') else {}
        if r.ok and data.get('valid') and data.get('account'): return data['account'], None
        return None, 'Код неверный, уже использован или аккаунт eTaiyr неактивен.'
    except requests.RequestException: return None, 'eTaiyr временно недоступен.'

@app.route('/')
def home():
    u = me()
    if u:
        destination = '/admin' if u.role == 'admin' else '/accounts'
        action = f'<a class="btn" href="{destination}">Перейти в кабинет</a>'
    else:
        action = '<a class="btn" href="/login">Войти в Limon Bank</a>'
    banners = Banner.query.filter_by(active=True).order_by(Banner.sort_order.asc()).all()
    banner_html = ''.join(
        f'<a class="banner" href="{b.target_url}"><img src="/uploads/{b.image_name}" alt="{b.title}"></a>'
        for b in banners
    )
    return page(
        '<section class="hero"><h1>Добро пожаловать в Limon Bank 🍋</h1>'
        '<p>Цифровой банк Республики Тайыр — демонстрационный проект.</p>'
        + action + '</section>'
        + ('<div class="card">' + banner_html + '</div>' if banner_html else '')
        + '<div class="grid">'
        '<a class="card" href="/offers"><h2>Кредиты и депозиты</h2><p>Посмотреть предложения банка.</p></a>'
        '<a class="card" href="/login"><h2>Личный кабинет</h2><p>Войти через eTaiyr.</p></a>'
        '</div>'
    )

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        login_name=request.form.get('login','').strip()
        password=request.form.get('password','')
        code=re.sub(r'\D','',request.form.get('code',''))
        if len(login_name)<2 or len(code)!=6:
            flash('Проверь логин и шестизначный код.')
            return redirect('/login')

        admin_user=User.query.filter_by(login=login_name,role='admin').first()
        if admin_user:
            if not admin_user.active:
                flash('Доступ администратора отключён.')
                return redirect('/login')
            if not admin_user.password_hash or not check_password_hash(admin_user.password_hash,password):
                flash('Неверный пароль Limon Bank.')
                return redirect('/login')
            linked_login='adminbank' if admin_user.is_main else admin_user.etaiyr_login
            if not linked_login:
                flash('У администратора не настроена привязка к eTaiyr.')
                return redirect('/login')
            verified,error=verify_code(linked_login,code)
            if error:
                flash(error)
                return redirect('/login')
            if verified.get('role')!='admin':
                flash('Привязанный аккаунт eTaiyr не имеет роли администратора.')
                return redirect('/login')
            session.clear()
            session['uid']=admin_user.id
            session['role']='admin'
            flash('Вход администратора успешно выполнен.')
            return redirect('/admin')

        user=User.query.filter_by(login=login_name,role='customer').first()
        if not user:
            flash('Аккаунт гражданина Limon Bank не найден.')
            return redirect('/login')
        if not user.active:
            flash('Доступ к Limon Bank отключён.')
            return redirect('/login')
        verified,error=verify_code(user.login,code)
        if error:
            flash(error)
            return redirect('/login')
        if verified.get('role')!='citizen':
            flash('Для входа гражданина нужен аккаунт с ролью citizen в eTaiyr.')
            return redirect('/login')
        session.clear()
        session['uid']=user.id
        session['role']='customer'
        flash('Вход выполнен.')
        return redirect('/accounts')

    return page('''
    <div class="card" style="max-width:480px;margin:35px auto">
        <h1>Вход в Limon Bank</h1>
        <p class="muted">Граждане входят через eTaiyr. Администраторы используют логин и пароль Limon Bank, а также код привязанного аккаунта eTaiyr.</p>
        <form method="post">
            <label>Логин</label>
            <input name="login" autocomplete="username" required>
            <label>Пароль Limon Bank (только для администраторов)</label>
            <input name="password" type="password" autocomplete="current-password">
            <label>Шестизначный код eTaiyr</label>
            <input name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required>
            <button type="submit">Войти</button>
        </form>
        <p class="muted">Публичной регистрации нет. Аккаунты создаёт главный администратор.</p>
    </div>
    ''')

@app.route('/logout')
def logout(): session.clear(); return redirect('/')

@app.route('/accounts')
@login_required
def accounts():
    u=me(); rows=Account.query.filter_by(user_id=u.id).order_by(Account.id.asc()).all()
    cards=''.join(f'<div class="card"><span class="pill">{a.kind}</span><h2>{a.title}</h2><div class="balance">{a.balance:,} ₸</div><p class="muted">№ {a.number} · '+('Заморожен' if a.frozen else 'Активен')+'</p><form method="post" action="/account/'+str(a.id)+'/freeze"><button class="dark">Заморозить / разморозить</button></form></div>' for a in rows)
    return page('<h1>Мои счета</h1><div class="grid">'+(cards or '<div class="card">Счета пока не созданы. Обратись к администратору.</div>')+'</div>')
@app.route('/account/<int:aid>/freeze',methods=['POST'])
@login_required
def freeze_account(aid):
    a=Account.query.filter_by(id=aid,user_id=me().id).first_or_404(); a.frozen=not a.frozen; db.session.commit(); flash('Статус счёта изменён.'); return redirect('/accounts')

@app.route('/offers')
def offers():
    rows=Offer.query.filter_by(active=True).order_by(Offer.id.desc()).all()
    cards=''.join(f'<div class="card"><span class="pill">{"Кредит" if o.kind=="credit" else "Депозит"} · {"Бизнес" if o.audience=="business" else "Личный"}</span><h2>{o.name}</h2><p><b>{o.rate:g}% годовых</b></p><p>Сумма: {o.min_amount:,}–{o.max_amount:,} ₸</p><p>Срок: {o.term_months} мес.</p><p>{o.description}</p><a class="btn" href="/apply/{o.id}">Подробнее и заявка</a></div>' for o in rows)
    return page('<h1>Кредиты и депозиты</h1><div class="grid">'+(cards or '<div class="card"><p>Сейчас нет доступных предложений. Администратор ещё не опубликовал продукты.</p></div>')+'</div>')
@app.route('/apply/<int:oid>',methods=['GET','POST'])
@login_required
def apply_offer(oid):
    u=me(); o=Offer.query.filter_by(id=oid,active=True).first_or_404()
    if o.audience=='business' and not Account.query.filter_by(user_id=u.id,kind='business').first(): abort(403)
    try: questions=json.loads(o.questions_json or '[]')
    except Exception: questions=DEFAULT_QUESTIONS
    if request.method=='POST':
        try: amount=int(request.form.get('amount','0'))
        except ValueError: amount=0
        if not o.min_amount<=amount<=o.max_amount: flash('Сумма должна быть в пределах предложения.')
        elif o.agreement and request.form.get('agree')!='yes': flash('Нужно подтвердить соглашение.')
        else:
            answers={q['key']:request.form.get(q['key'],'').strip() for q in questions}
            missing=any(q.get('required') and not answers.get(q['key']) for q in questions)
            if missing: flash('Заполни все обязательные поля.')
            else:
                code=re.sub(r'\D','',request.form.get('code','')); verified,error=verify_code(u.login,code)
                if error: flash(error+' Заявка не отправлена.')
                else:
                    app_row=Application(user_id=u.id,offer_id=o.id,amount=amount,answers_json=json.dumps(answers,ensure_ascii=False),agreement_version=hashlib.sha256((o.agreement or 'no-agreement').encode()).hexdigest())
                    db.session.add(app_row); db.session.commit(); flash('Заявка отправлена на проверку.'); return redirect('/my-applications')
    fields=''.join(f'<label>{q.get("label",q["key"])}'+(' *' if q.get('required') else '')+'</label>'+ (f'<textarea name="{q["key"]}" {"required" if q.get("required") else ""}></textarea>' if q.get('type')=='long' else f'<input name="{q["key"]}" type="{"number" if q.get("type")=="number" else "text"}" {"required" if q.get("required") else ""}>') for q in questions)
    agreement=f'<div class="notice">{o.agreement}</div><label><input style="display:inline;width:auto" type="checkbox" name="agree" value="yes" required> Я ознакомился и согласен с соглашением</label>' if o.agreement else ''
    return page(f'<div class="card"><h1>{o.name}</h1><p>{o.description}</p><p><b>{o.rate:g}% годовых</b> · {o.term_months} месяцев</p><form method="post"><label>Сумма, ₸</label><input type="number" name="amount" min="{o.min_amount}" max="{o.max_amount}" required>{fields}{agreement}<label>Код eTaiyr для отправки</label><input name="code" inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6" required><button>Подтвердить и отправить</button></form></div>')
@app.route('/my-applications')
@login_required
def my_applications():
    rows=Application.query.filter_by(user_id=me().id).order_by(Application.created_at.desc()).all()
    body=''.join(f'<div class="tile"><b>{a.offer.name}</b><p>{a.amount:,} ₸ · {a.status}</p><small>{a.created_at:%d.%m.%Y}</small><p>{a.reason}</p></div>' for a in rows)
    return page('<div class="card"><h1>Мои заявки</h1>'+(body or 'Заявок пока нет.')+'</div>')
@app.route('/transfer',methods=['GET','POST'])
@login_required
def transfer():
    u=me(); accounts=Account.query.filter_by(user_id=u.id,frozen=False).all()
    if request.method=='POST':
        src=Account.query.filter_by(id=request.form.get('from_id',type=int),user_id=u.id,frozen=False).first(); dst=Account.query.filter_by(number=request.form.get('to_number','').strip()).first()
        try: amount=int(request.form.get('amount','0'))
        except ValueError: amount=0
        fee=get_fee(amount) if dst and dst.user_id!=u.id else 0
        if not src or not dst or amount<=0: flash('Проверь счёт и сумму.')
        elif src.id==dst.id: flash('Нельзя переводить на тот же счёт.')
        elif dst.frozen: flash('Счёт получателя заморожен.')
        elif src.balance<amount+fee: flash('Недостаточно средств с учётом комиссии.')
        else:
            status='Ожидает одобрения' if amount>10000 and dst.user_id!=u.id else 'Выполнен'
            tx=Transaction(from_account=src.number,to_account=dst.number,amount=amount,fee=fee,status=status,note='Перевод гражданину')
            if status=='Выполнен':
                src.balance-=amount+fee; dst.balance+=amount
                if fee:
                    ca=commission_account()
                    if ca: ca.balance+=fee
            db.session.add(tx); db.session.commit(); flash('Перевод создан: '+status); return redirect('/accounts')
    options=''.join(f'<option value="{a.id}">{a.title} · {a.number} · {a.balance:,} ₸</option>' for a in accounts)
    return page('<div class="card"><h1>Перевод</h1><p class="muted">Комиссия 2% при сумме от 5 000 ₸. Переводы свыше 10 000 ₸ ожидают проверки администратора.</p><form method="post"><label>С какого счёта</label><select name="from_id">'+options+'</select><label>Номер счёта получателя</label><input name="to_number" maxlength="12" pattern="[0-9]{12}" required><label>Сумма, ₸</label><input type="number" name="amount" min="1" required><button>Создать перевод</button></form></div>')

@app.route('/products')
@login_required
def my_products():
    loans=Loan.query.filter_by(user_id=me().id).order_by(Loan.id.desc()).all(); deposits=Deposit.query.filter_by(user_id=me().id).order_by(Deposit.id.desc()).all()
    l=''.join(f'<div class="tile">Кредит #{x.id} · остаток {x.remaining_balance:,} ₸ · платёж {x.monthly_payment:,} ₸/мес. · {x.status}</div>' for x in loans)
    d=''.join(f'<div class="tile">Депозит #{x.id} · сумма {x.principal:,} ₸ · начислено {x.accrued_interest:,.2f} ₸ · {x.status}</div>' for x in deposits)
    return page('<div class="card"><h1>Мои продукты</h1><h2>Кредиты</h2>'+(l or 'Нет активных кредитов.')+'<h2>Депозиты</h2>'+(d or 'Нет депозитов.')+'</div>')

@app.route('/loan/<int:loan_id>/pay',methods=['POST'])
@login_required
def pay_loan(loan_id):
    loan=Loan.query.filter_by(id=loan_id,user_id=me().id,status='Активен').first_or_404(); amount=min(loan.monthly_payment,loan.remaining_balance)
    if loan.account.frozen or loan.account.balance<amount: flash('Недостаточно средств или счёт заморожен.')
    else:
        loan.account.balance-=amount; loan.remaining_balance-=amount
        db.session.add(Transaction(from_account=loan.account.number,amount=amount,kind='Погашение кредита',status='Выполнен',note=f'Кредит #{loan.id}'))
        if loan.remaining_balance<=0: loan.status='Погашен'
        db.session.commit(); flash('Платёж по кредиту принят.')
    return redirect('/products')

@app.route('/admin')
@login_required
def admin_home():
    if me().role!='admin': abort(403)
    nav='''<div class="grid"><a class="card" href="/admin/citizens"><h2>Граждане и счета</h2><p>Создание клиентских профилей и счетов</p></a><a class="card" href="/admin/business-accounts"><h2>Бизнес-счета и налоги</h2><p>Создание бизнес-счёта и начисление налога</p></a><a class="card" href="/admin/offers"><h2>Кредиты и депозиты</h2><p>Предложения, ставки, анкеты и соглашения</p></a><a class="card" href="/admin/applications"><h2>Заявки</h2><p>Рассмотрение и решения</p></a><a class="card" href="/admin/settings"><h2>Настройки банка</h2><p>Комиссии и обслуживание</p></a><a class="card" href="/admin/staff"><h2>Администраторы</h2><p>Добавление сотрудников и права</p></a><a class="card" href="/admin/banners"><h2>Баннеры</h2><p>Реклама и внутренние ссылки</p></a><a class="card" href="/admin/transactions"><h2>Операции</h2><p>Проверка ожидающих переводов</p></a></div>'''
    return page('<h1>Панель управления</h1><p class="muted">Главный администратор может настраивать все разделы. Сотрудники видят только разрешённые им инструменты.</p>'+nav)
@app.route('/admin/citizens',methods=['GET','POST'])
@login_required
@permission('citizens')
def admin_citizens():
    if request.method=='POST':
        login_name=request.form.get('login','').strip(); name=request.form.get('full_name','').strip()
        if not login_name or login_name.lower()=='admin': flash('Укажи логин гражданина, отличный от admin.')
        elif User.query.filter_by(login=login_name).first(): flash('Этот логин уже добавлен.')
        else:
            u=User(login=login_name,full_name=name,role='customer'); db.session.add(u); db.session.flush()
            title=request.form.get('title','Личный счёт').strip() or 'Личный счёт'
            try:
                balance=max(0,int(request.form.get('balance','0')))
            except (TypeError,ValueError):
                balance=0
            a=Account(number=new_account_number(),user_id=u.id,title=title,kind='personal',balance=balance)
            db.session.add(a); db.session.commit(); flash('Гражданин и счёт созданы. При входе он подтвердит логин кодом eTaiyr.')
        return redirect('/admin/citizens')
    rows=User.query.filter_by(role='customer').order_by(User.id.desc()).all()
    table=''.join(f'<tr><td>{u.full_name or "—"}</td><td>{u.login}</td><td>{"Активен" if u.active else "Отключён"}</td><td>{len(u.accounts)} сч.</td></tr>' for u in rows)
    return page('<div class="card"><h1>Создать профиль гражданина</h1><form method="post"><label>Логин eTaiyr</label><input name="login" required><label>ФИО для отображения</label><input name="full_name"><label>Название первого счёта</label><input name="title" value="Личный счёт"><label>Начальный баланс, ₸</label><input type="number" min="0" name="balance" value="0"><button>Создать гражданина и счёт</button></form></div><div class="card"><h2>Граждане Limon Bank</h2><div class="tablewrap"><table><tr><th>ФИО</th><th>Логин</th><th>Статус</th><th>Счета</th></tr>'+table+'</table></div></div>')
@app.route('/admin/business-accounts',methods=['GET','POST'])
@login_required
@permission('citizens')
def admin_business_accounts():
    if request.method=='POST':
        action=request.form.get('action')
        if action=='create':
            u=db.session.get(User,request.form.get('user_id',type=int)); name=request.form.get('business_name','').strip()
            try: balance=max(0,int(request.form.get('balance','0'))); rate=max(0,min(100,float(request.form.get('tax_rate','5'))))
            except ValueError: balance=0; rate=5
            if not u or u.role!='customer' or not name: flash('Выбери гражданина и укажи название бизнеса.')
            else:
                db.session.add(Account(number=new_account_number(),user_id=u.id,title='Бизнес-счёт',kind='business',balance=balance,business_name=name,tax_rate=rate)); db.session.commit(); flash('Бизнес-счёт создан.')
        elif action=='tax':
            acc=db.session.get(Account,request.form.get('account_id',type=int)); amount=request.form.get('amount',type=int)
            if not acc or acc.kind!='business' or not amount or amount<=0: flash('Проверь бизнес-счёт и сумму налога.')
            elif acc.balance<amount: flash('На бизнес-счёте недостаточно виртуальных средств.')
            else:
                acc.balance-=amount; db.session.add(Transaction(from_account=acc.number,amount=amount,kind='Налог',status='Выполнен',note='Начисление администратором')); db.session.commit(); flash('Налог списан с бизнес-счёта.')
        return redirect('/admin/business-accounts')
    citizens=User.query.filter_by(role='customer').all(); opts=''.join(f'<option value="{u.id}">{u.full_name or u.login} · {u.login}</option>' for u in citizens)
    accs=Account.query.filter_by(kind='business').all(); rows=''.join(f'<div class="tile"><b>{a.business_name}</b> · {a.number} · {a.balance:,} ₸ · ставка {a.tax_rate:g}%</div>' for a in accs)
    account_opts=''.join(f'<option value="{a.id}">{a.business_name} · {a.number} · баланс {a.balance:,} ₸</option>' for a in accs)
    return page('<div class="card"><h1>Создать бизнес-счёт</h1><form method="post"><input type="hidden" name="action" value="create"><label>Владелец</label><select name="user_id">'+opts+'</select><label>Название бизнеса</label><input name="business_name" required><label>Начальный баланс, ₸</label><input type="number" min="0" name="balance" value="0"><label>Налоговая ставка, %</label><input type="number" min="0" max="100" step="0.1" name="tax_rate" value="5"><button>Создать бизнес-счёт</button></form></div><div class="card"><h2>Начислить налог вручную</h2><form method="post"><input type="hidden" name="action" value="tax"><label>Бизнес-счёт</label><select name="account_id">'+account_opts+'</select><label>Сумма налога, ₸</label><input type="number" min="1" name="amount" required><button>Списать налог</button></form></div><div class="card"><h2>Бизнес-счета</h2>'+rows+'</div>')

@app.route('/admin/offers',methods=['GET','POST'])
@login_required
@permission('offers')
def admin_offers():
    if request.method=='POST':
        kind=request.form.get('kind'); audience=request.form.get('audience'); name=request.form.get('name','').strip()
        try: rate=float(request.form.get('rate',0)); mn=int(request.form.get('min_amount',0)); mx=int(request.form.get('max_amount',0)); term=int(request.form.get('term_months',0))
        except ValueError: rate=-1; mn=0; mx=0; term=0
        if kind not in ('credit','deposit') or audience not in ('personal','business') or not name or rate<0 or mn<1 or mx<mn or term<1: flash('Проверь параметры предложения.')
        else:
            try:
                qs=json.loads(request.form.get('questions_json') or json.dumps(DEFAULT_QUESTIONS,ensure_ascii=False))
                if not isinstance(qs,list): raise ValueError()
                for q in qs:
                    if not isinstance(q,dict) or not q.get('key') or not q.get('label'): raise ValueError()
            except Exception: flash('Анкета должна быть корректным JSON-массивом вопросов.')
            else:
                db.session.add(Offer(kind=kind,audience=audience,name=name,rate=rate,min_amount=mn,max_amount=mx,term_months=term,description=request.form.get('description',''),agreement=request.form.get('agreement',''),questions_json=json.dumps(qs,ensure_ascii=False)))
                db.session.commit(); flash('Предложение опубликовано.')
        return redirect('/admin/offers')
    rows=Offer.query.order_by(Offer.id.desc()).all(); cards=''.join(f'<div class="tile"><b>{o.name}</b> · {o.kind} · {o.rate:g}% · {"Активно" if o.active else "Скрыто"}<form method="post" action="/admin/offers/{o.id}/toggle"><button class="dark">Переключить доступность</button></form></div>' for o in rows)
    default=json.dumps(DEFAULT_QUESTIONS,ensure_ascii=False,indent=2)
    return page('<div class="card"><h1>Новое предложение</h1><form method="post"><label>Тип</label><select name="kind"><option value="credit">Кредит</option><option value="deposit">Депозит</option></select><label>Аудитория</label><select name="audience"><option value="personal">Личный</option><option value="business">Бизнес</option></select><label>Название</label><input name="name" required><label>Ставка, % годовых</label><input type="number" step="0.01" name="rate" required><label>Минимальная сумма, ₸</label><input type="number" name="min_amount" required><label>Максимальная сумма, ₸</label><input type="number" name="max_amount" required><label>Срок, месяцев</label><input type="number" name="term_months" min="1" required><label>Описание и условия</label><textarea name="description"></textarea><label>Соглашение, которое увидит гражданин</label><textarea name="agreement"></textarea><label>Анкета (JSON). Можно менять поля, обязательность и типы.</label><textarea name="questions_json" rows="10">'+default+'</textarea><button>Опубликовать предложение</button></form></div><div class="card"><h2>Все предложения</h2>'+cards+'</div>')
@app.route('/admin/offers/<int:oid>/toggle',methods=['POST'])
@login_required
@permission('offers')
def toggle_offer(oid):
    o=db.session.get(Offer,oid) or abort(404); o.active=not o.active; db.session.commit(); flash('Доступность предложения изменена.'); return redirect('/admin/offers')
@app.route('/admin/applications',methods=['GET','POST'])
@login_required
@permission('applications')
def admin_applications():
    if request.method=='POST':
        a=db.session.get(Application,request.form.get('app_id',type=int))
        if not a: abort(404)
        action=request.form.get('status'); reason=request.form.get('reason','').strip()
        if a.status!='На проверке': flash('Эта заявка уже рассмотрена.')
        elif action=='Отклонена': a.status=action; a.reason=reason or 'Причина не указана'; a.reviewed_at=datetime.utcnow(); db.session.commit(); flash('Заявка отклонена.')
        elif action=='Одобрена':
            if a.offer.kind=='credit':
                acc=Account.query.filter_by(user_id=a.user_id,kind='business' if a.offer.audience=='business' else 'personal').first()
                if not acc: flash('У гражданина нет личного счёта. Сначала создай счёт.')
                else:
                    acc.balance+=a.amount; db.session.add(Transaction(to_account=acc.number,amount=a.amount,kind='Зачисление кредита',status='Выполнен',note=f'Одобрена заявка #{a.id}'))
                    monthly = round(a.amount * (a.offer.rate/1200) / (1-(1+a.offer.rate/1200)**(-a.offer.term_months))) if a.offer.rate else math.ceil(a.amount/a.offer.term_months)
                    db.session.add(Loan(user_id=a.user_id,account_id=acc.id,application_id=a.id,principal=a.amount,annual_rate=a.offer.rate,term_months=a.offer.term_months,monthly_payment=monthly,remaining_balance=monthly*a.offer.term_months))
                    a.status='Одобрена'; a.reason='Сумма зачислена на счёт'; a.reviewed_at=datetime.utcnow(); db.session.commit(); flash('Кредит одобрен, виртуальные средства зачислены.')
            else:
                acc=Account.query.filter_by(user_id=a.user_id,kind='business' if a.offer.audience=='business' else 'personal').first()
                if not acc or acc.balance<a.amount: flash('Недостаточно средств на личном счёте для размещения депозита.')
                else:
                    acc.balance-=a.amount; db.session.add(Transaction(from_account=acc.number,amount=a.amount,kind='Открытие депозита',status='Выполнен',note=f'Одобрена заявка #{a.id}'))
                    db.session.add(Deposit(user_id=a.user_id,account_id=acc.id,application_id=a.id,principal=a.amount,annual_rate=a.offer.rate,term_months=a.offer.term_months))
                    a.status='Одобрена'; a.reason='Депозит открыт; проценты начисляются при посещении сайта по завершении каждого месяца.'; a.reviewed_at=datetime.utcnow(); db.session.commit(); flash('Депозит открыт, сумма списана с виртуального счёта.')
        else: flash('Неизвестное решение.')
        return redirect('/admin/applications')
    rows=Application.query.order_by(Application.id.desc()).all(); cards=''.join(f'<div class="tile"><b>#{a.id} · {a.offer.name}</b><p>{a.user.full_name or a.user.login} · {a.amount:,} ₸ · {a.status}</p><p>{a.answers_json}</p><form method="post"><input type="hidden" name="app_id" value="{a.id}"><input name="reason" placeholder="Причина отказа / комментарий"><button name="status" value="Одобрена">Одобрить</button> <button class="dark" name="status" value="Отклонена">Отклонить</button></form></div>' for a in rows)
    return page('<div class="card"><h1>Заявки граждан</h1>'+(cards or 'Заявок пока нет.')+'</div>')
@app.route('/admin/settings',methods=['GET','POST'])
@login_required
@permission('settings')
def admin_settings():
    if request.method=='POST':
        try: fee=max(0,int(request.form.get('monthly_fee','0'))); day=max(1,min(28,int(request.form.get('billing_day','1'))))
        except ValueError: flash('Проверь числовые значения.')
        else: set_setting('monthly_fee',fee); set_setting('billing_day',day); db.session.commit(); flash('Настройки сохранены.')
        return redirect('/admin/settings')
    return page(f'<div class="card"><h1>Настройки банка</h1><form method="post"><label>Ежемесячная плата за каждый личный счёт, ₸</label><input type="number" min="0" name="monthly_fee" value="{setting("monthly_fee","0")}"><label>Дата списания (день месяца, 1–28)</label><input type="number" min="1" max="28" name="billing_day" value="{setting("billing_day","1")}"><p class="notice">Списание выполняется автоматически при первом обращении к сайту в установленном месяце. Недостаток средств фиксируется как неоплаченная запись.</p><button>Сохранить</button></form></div>')
@app.route('/admin/staff',methods=['GET','POST'])
@login_required
@permission('staff')
def admin_staff():
    if not me().is_main:
        abort(403)
    if request.method=='POST':
        login_name=request.form.get('login','').strip()
        etaiyr_login=request.form.get('etaiyr_login','').strip()
        name=request.form.get('full_name','').strip()
        password=request.form.get('password','')
        perms=request.form.getlist('permissions')
        if not login_name or login_name.lower()=='admin':
            flash('Укажи отдельный логин Limon Bank.')
        elif not etaiyr_login:
            flash('Укажи логин привязанного аккаунта eTaiyr.')
        elif User.query.filter_by(login=login_name).first():
            flash('Такой логин Limon Bank уже существует.')
        elif len(password)<8:
            flash('Пароль администратора должен содержать минимум 8 символов.')
        elif User.query.filter(User.role=='admin',User.etaiyr_login==etaiyr_login).first():
            flash('Этот аккаунт eTaiyr уже привязан к администратору.')
        else:
            staff=User(
                login=login_name, etaiyr_login=etaiyr_login,
                password_hash=generate_password_hash(password),
                full_name=name, role='admin', is_main=False, active=True,
                permissions_json=json.dumps(perms)
            )
            db.session.add(staff)
            db.session.commit()
            flash('Администратор создан.')
        return redirect('/admin/staff')

    staff=User.query.filter_by(role='admin',is_main=False).order_by(User.id.desc()).all()
    items=''.join(
        f'<div class="tile"><b>{x.full_name or x.login}</b>'
        f'<p>Логин Limon Bank: {x.login}</p>'
        f'<p>Аккаунт eTaiyr: {x.etaiyr_login or "Не указан"}</p>'
        f'<p>{"Активен" if x.active else "Отключён"}</p>'
        f'<form method="post" action="/admin/staff/{x.id}/toggle">'
        f'<button class="dark">Включить / отключить</button></form></div>'
        for x in staff
    )
    permission_options=[
        ('citizens','Граждане и счета'),('offers','Кредиты и депозиты'),
        ('applications','Заявки'),('settings','Настройки'),
        ('staff','Администраторы'),('banners','Баннеры'),('transactions','Операции')
    ]
    permission_html=''.join(
        f'<label><input style="display:inline;width:auto" type="checkbox" name="permissions" value="{p}"> {label}</label><br>'
        for p,label in permission_options
    )
    return page(f'''
    <div class="card">
        <h1>Добавить администратора</h1>
        <form method="post">
            <label>Логин Limon Bank</label><input name="login" required>
            <label>Имя сотрудника</label><input name="full_name">
            <label>Логин привязанного аккаунта eTaiyr</label><input name="etaiyr_login" required>
            <label>Пароль Limon Bank (минимум 8 символов)</label>
            <input name="password" type="password" minlength="8" required>
            <h2>Права доступа</h2>{permission_html}
            <button type="submit">Создать администратора</button>
        </form>
    </div>
    <div class="card"><h2>Администраторы</h2>{items or '<p>Других администраторов пока нет.</p>'}</div>
    ''')
@app.route('/admin/staff/<int:uid>/toggle',methods=['POST'])
@login_required
@permission('staff')
def toggle_staff(uid):
    if not me().is_main: abort(403)
    u=db.session.get(User,uid) or abort(404)
    if u.is_main: abort(403)
    u.active=not u.active; db.session.commit(); flash('Доступ сотрудника изменён.'); return redirect('/admin/staff')
@app.route('/admin/banners',methods=['GET','POST'])
@login_required
@permission('banners')
def admin_banners():
    if request.method=='POST':
        f=request.files.get('image'); target=request.form.get('target_url','')
        if not f or not target.startswith('/') or target.startswith('//'): flash('Загрузи изображение и укажи внутреннюю ссылку.')
        else:
            ext=os.path.splitext(secure_filename(f.filename))[1].lower()
            if ext not in ('.png','.jpg','.jpeg','.webp'): flash('Разрешены PNG, JPG и WEBP.')
            else:
                name=secrets.token_hex(12)+ext; f.save(os.path.join(app.config['UPLOAD_FOLDER'],name)); db.session.add(Banner(image_name=name,title=request.form.get('title',''),target_url=target)); db.session.commit(); flash('Баннер добавлен.')
        return redirect('/admin/banners')
    rows=Banner.query.all(); items=''.join(f'<div class="tile">{b.title} · <a href="{b.target_url}">{b.target_url}</a></div>' for b in rows)
    return page('<div class="card"><h1>Баннеры</h1><form method="post" enctype="multipart/form-data"><label>Изображение</label><input type="file" name="image" accept="image/png,image/jpeg,image/webp" required><label>Название</label><input name="title"><label>Внутренняя ссылка</label><input name="target_url" value="/offers" required><button>Добавить баннер</button></form>'+items+'</div>')
@app.route('/admin/transactions',methods=['GET','POST'])
@login_required
@permission('transactions')
def admin_transactions():
    if request.method=='POST':
        tx=db.session.get(Transaction,request.form.get('tx_id',type=int)) or abort(404)
        if tx.status!='Ожидает одобрения': flash('Операция уже обработана.')
        elif request.form.get('action')=='approve':
            src=Account.query.filter_by(number=tx.from_account).first(); dst=Account.query.filter_by(number=tx.to_account).first()
            if not src or not dst or src.balance<tx.amount+tx.fee: tx.status='Отклонён'; tx.note='Недостаточно средств на момент проверки'; db.session.commit(); flash('Операция отклонена.')
            else:
                src.balance-=tx.amount+tx.fee; dst.balance+=tx.amount
                if tx.fee:
                    ca=commission_account()
                    if ca: ca.balance+=tx.fee
                tx.status='Выполнен'; db.session.commit(); flash('Перевод выполнен.')
        else: tx.status='Отклонён'; tx.note=request.form.get('reason','Отклонено администратором')[:500]; db.session.commit(); flash('Перевод отклонён.')
        return redirect('/admin/transactions')
    rows=Transaction.query.order_by(Transaction.id.desc()).limit(100).all(); items=''.join(f'<div class="tile">#{t.id} · {t.amount:,} ₸ · комиссия {t.fee:,} ₸ · {t.status}<p>{t.from_account} → {t.to_account}</p>'+ (f'<form method="post"><input type="hidden" name="tx_id" value="{t.id}"><button name="action" value="approve">Одобрить</button> <button class="dark" name="action" value="reject">Отклонить</button><input name="reason" placeholder="Причина отказа"></form>' if t.status=='Ожидает одобрения' else '')+'</div>' for t in rows)
    return page('<div class="card"><h1>Операции</h1>'+items+'</div>')

def add_months(d, months):
    m=d.month-1+months; y=d.year+m//12; m=m%12+1
    return date(y,m,min(d.day,calendar.monthrange(y,m)[1]))

def run_monthly_jobs():
    today=date.today(); fee=int(setting('monthly_fee','0') or 0); billing_day=int(setting('billing_day','1') or 1)
    if fee>0 and today.day>=billing_day:
        month=today.strftime('%Y-%m')
        for acc in Account.query.filter_by(kind='personal').all():
            if BillingRecord.query.filter_by(account_id=acc.id,billing_month=month).first(): continue
            paid=acc.balance>=fee and not acc.frozen
            if paid:
                acc.balance-=fee
                db.session.add(Transaction(from_account=acc.number,amount=fee,kind='Обслуживание счёта',status='Выполнен',note=month))
            db.session.add(BillingRecord(account_id=acc.id,billing_month=month,amount=fee,paid=paid))
        db.session.commit()
    # Monthly interest is caught up on the next site request, even after a quiet period.
    for dep in Deposit.query.filter_by(status='Активен').all():
        months=0
        while add_months(dep.last_interest_date,1)<=today and months<240:
            dep.last_interest_date=add_months(dep.last_interest_date,1)
            dep.accrued_interest += dep.principal*dep.annual_rate/1200
            months+=1
        maturity=add_months(dep.start_date,dep.term_months)
        if today>=maturity:
            dep.account.balance += dep.principal + int(dep.accrued_interest)
            db.session.add(Transaction(to_account=dep.account.number,amount=dep.principal+int(dep.accrued_interest),kind='Закрытие депозита',status='Выполнен',note=f'Депозит #{dep.id}'))
            dep.status='Завершён'
    if db.session.dirty or db.session.new: db.session.commit()

@app.before_request
def process_monthly_jobs():
    if request.endpoint not in ('static','uploads'):
        try: run_monthly_jobs()
        except Exception: db.session.rollback()

@app.errorhandler(403)
def forbidden(e): return page('<div class="card"><h1>Нет доступа</h1><p>У этой учётной записи нет разрешения на раздел.</p></div>'),403

def migrate_database():
    # Создаём отсутствующие таблицы, не удаляя старые данные.
    db.create_all()
    user_columns={c['name'] for c in inspect(db.engine).get_columns('user')}
    with db.engine.begin() as connection:
        if 'etaiyr_login' not in user_columns:
            connection.execute(text(
                "ALTER TABLE \"user\" ADD COLUMN etaiyr_login VARCHAR(80) NOT NULL DEFAULT ''"
            ))
        if 'password_hash' not in user_columns:
            connection.execute(text(
                "ALTER TABLE \"user\" ADD COLUMN password_hash VARCHAR(255) NOT NULL DEFAULT ''"
            ))
    offer_columns={c['name'] for c in inspect(db.engine).get_columns('offer')}
    if 'agreement' not in offer_columns:
        with db.engine.begin() as connection:
            connection.execute(text(
                "ALTER TABLE offer ADD COLUMN agreement TEXT NOT NULL DEFAULT ''"
            ))

    main_admin=User.query.filter_by(is_main=True).first()
    if not main_admin:
        main_admin=User.query.filter_by(login='admin').first()
    if not main_admin:
        main_admin=User(
            login='admin', full_name='Главный администратор', role='admin',
            is_main=True, active=True, etaiyr_login='adminbank',
            permissions_json='[\"all\"]',
            password_hash=generate_password_hash('admin')
        )
        db.session.add(main_admin)
    else:
        main_admin.login='admin'
        main_admin.full_name=main_admin.full_name or 'Главный администратор'
        main_admin.role='admin'
        main_admin.is_main=True
        main_admin.active=True
        main_admin.etaiyr_login='adminbank'
        main_admin.permissions_json='[\"all\"]'
        if not main_admin.password_hash:
            main_admin.password_hash=generate_password_hash('admin')
    db.session.commit()


with app.app_context():
    migrate_database()

if __name__=='__main__':
    app.run(host='0.0.0.0',port=int(os.getenv('PORT','5000')),debug=False)
