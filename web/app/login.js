// @ts-check
// Бутстрап login.html. Вынесен из инлайн-<script>, чтобы Vue мог грузиться с
// `defer` параллельно с разбором HTML: оба тега (`vue.global.prod.js` и этот)
// идут с `defer`, выполняются в порядке объявления, после построения DOM —
// значит, глобальный `Vue` уже определён к моменту запуска этого файла.
//
// HTTP-обёртки живут в `web/app/api.js` (подключается до этого файла).

const { createApp } = Vue;
const api = window.api;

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
        await api.login(this.email, this.password, this.clientId, this.clientSecret);
        window.location.href = safeNext();
      } catch (e) {
        this.error = e instanceof api.ApiError ? e.message : String(e);
      } finally {
        this.busy = false;
      }
    },
  },
}).mount('#app');
