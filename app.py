
from flask import Flask, render_template, request, redirect, url_for, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import os

basedir = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'a_default_secret_key_for_dev')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///' + os.path.join(basedir, 'instance', 'db.sqlite'))
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SESSION_COOKIE_NAME'] = 'session'

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Association table for User and ChatRoom
members = db.Table('members',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('chat_room_id', db.Integer, db.ForeignKey('chat_room.id'), primary_key=True)
)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True)
    password = db.Column(db.String(100))
    chat_rooms = db.relationship('ChatRoom', secondary=members, backref=db.backref('members', lazy='dynamic'))

class ChatRoom(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True)
    host_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    host = db.relationship('User', backref=db.backref('hosted_rooms', lazy=True))
    messages = db.relationship('Message', backref='chat_room', lazy=True)

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(500))
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    user = db.relationship('User', backref=db.backref('messages', lazy=True))
    chat_room_id = db.Column(db.Integer, db.ForeignKey('chat_room.id'))

class ChatRoomInvite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    chat_room_id = db.Column(db.Integer, db.ForeignKey('chat_room.id'))
    chat_room = db.relationship('ChatRoom', backref='invites')
    inviter_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    inviter = db.relationship('User', foreign_keys=[inviter_id])
    invitee_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    invitee = db.relationship('User', foreign_keys=[invitee_id])

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and check_password_hash(user.password, request.form['password']):
            login_user(user)
            session['user_id'] = user.id
            return redirect(url_for('index'))
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user:
            return redirect(url_for('signup'))
        hashed_password = generate_password_hash(request.form['password'], method='pbkdf2:sha256')
        new_user = User(username=request.form['username'], password=hashed_password)
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for('login'))
    return render_template('signup.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    return render_template('index.html')

@app.route('/get_chat_rooms')
@login_required
def get_chat_rooms():
    chat_rooms = current_user.chat_rooms
    return jsonify({'chat_rooms': [{'id': room.id, 'name': room.name} for room in chat_rooms]})

@app.route('/get_invites')
@login_required
def get_invites():
    invites = ChatRoomInvite.query.filter_by(invitee_id=current_user.id).all()
    return jsonify({'invites': [{'id': invite.id, 'chat_room': {'name': invite.chat_room.name}, 'inviter': {'username': invite.inviter.username}} for invite in invites]})

@app.route('/create_chat_room', methods=['GET', 'POST'])
@login_required
def create_chat_room():
    if request.method == 'POST':
        new_room = ChatRoom(name=request.form['name'], host=current_user)
        new_room.members.append(current_user)
        db.session.add(new_room)
        db.session.commit()
        return redirect(url_for('chat_room', chat_room_id=new_room.id))
    return render_template('create_chat_room.html')

@app.route('/chat_room/<int:chat_room_id>', methods=['GET', 'POST'])
@login_required
def chat_room(chat_room_id):
    chat_room = ChatRoom.query.get_or_404(chat_room_id)
    if current_user not in chat_room.members:
        return redirect(url_for('index'))
    if request.method == 'POST':
        new_message = Message(text=request.form['text'], user=current_user, chat_room=chat_room)
        db.session.add(new_message)
        db.session.commit()
        return redirect(url_for('chat_room', chat_room_id=chat_room_id))
    return render_template('chat_room.html', chat_room=chat_room)

@app.route('/invite_user/<int:chat_room_id>', methods=['GET', 'POST'])
@login_required
def invite_user(chat_room_id):
    chat_room = ChatRoom.query.get_or_404(chat_room_id)
    if current_user != chat_room.host:
        return redirect(url_for('index'))
    if request.method == 'POST':
        user_to_invite = User.query.filter_by(id=request.form['user_id']).first()
        if user_to_invite and user_to_invite not in chat_room.members:
            new_invite = ChatRoomInvite(chat_room=chat_room, inviter=current_user, invitee=user_to_invite)
            db.session.add(new_invite)
            db.session.commit()
    users = User.query.all()
    return render_template('invite_user.html', chat_room=chat_room, users=users)

@app.route('/accept_invite/<int:invite_id>')
@login_required
def accept_invite(invite_id):
    invite = ChatRoomInvite.query.get_or_404(invite_id)
    if current_user == invite.invitee:
        if current_user not in invite.chat_room.members:
            invite.chat_room.members.append(current_user)
        db.session.delete(invite)
        db.session.commit()
    return redirect(url_for('index'))

@app.route('/decline_invite/<int:invite_id>')
@login_required
def decline_invite(invite_id):
    invite = ChatRoomInvite.query.get_or_404(invite_id)
    if current_user == invite.invitee:
        db.session.delete(invite)
        db.session.commit()
    return redirect(url_for('index'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1')
