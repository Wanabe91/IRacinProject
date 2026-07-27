// Бутстрап login.html. Вынесен из инлайн-<script>, чтобы Vue мог грузиться с
// `defer` параллельно с разбором HTML: оба тега (`vue.global.prod.js` и этот)
// идут с `defer`, выполняются в порядке объявления, после построения DOM —
// значит, глобальный `Vue` уже определён к моменту запуска этого файла.
const { createApp } = Vue;

// Куда уводить после входа. По умолчанию — на развилку; `?next=` приводит
// туда, откуда пилота развернул гейт (`/profile`). Берём только внутренний
// путь: один `/` в начале и дальше не разделитель. Обратный слэш проверяется
// наравне с прямым, потому что браузер нормализует его в URL: `/\evil.com`
// разбирается ровно как `//evil.com` — адрес чужого домена.
function safeNext() {
  const raw = new URLSearchParams(location.search).get('next') || '';
  return /^\/(?![/\\])/.test(raw) ? raw : '/main';
}

createApp({
  data() {
    return { email: '', password: '', clientId: '', clientSecret: '',
             busy: false, error: '' };
  },
  methods: {
    async submit() {
      this.busy = true;
      this.error = '';
      try {
        const r = await fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            email: this.email, password: this.password,
            client_id: this.clientId, client_secret: this.clientSecret,
          }),
        });
        if (r.ok) { window.location.href = safeNext(); return; }
        const body = await r.json().catch(() => ({}));
        this.error = body.detail || 'Вход не удался';
      } catch (e) {
        this.error = String(e);
      } finally {
        this.busy = false;
      }
    },
  },
}).mount('#app');
