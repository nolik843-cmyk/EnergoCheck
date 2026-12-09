
const DEMO = {
  consumers: [
    {name:"Иван Иванов", account:"A-1001", address:"ул. Лесная, 10", contract:"K-1001", tariff:"5.50", meter:"M-0001", reading:"1360.000"},
    {name:"Мария Петрова", account:"A-1002", address:"ул. Садовая, 22", contract:"K-1002", tariff:"6.20", meter:"M-0002", reading:"2315.000"},
    {name:"Алексей Смирнов", account:"A-1003", address:"ул. Озерная, 7", contract:"K-1003", tariff:"7.10", meter:"M-0003", reading:"3270.000"}
  ]
};

const A=(path,label,cls="")=>\`<a href="#\${path}" class="\${cls}">\${label}</a>\`;
const B=(path,label,cls="btn btn-primary")=>A(path,label,cls);
const input=(label,value="",type="text")=>\`<div class="mb-3"><label class="form-label">\${label}</label><input type="\${type}" class="form-control" value="\${value}"></div>\`;
const select=(label,items,value="")=>\`<div class="mb-3"><label class="form-label">\${label}</label><select class="form-select">\${items.map(x=>\`<option \${x===value?"selected":""}>\${x}</option>\`).join("")}</select></div>\`;
const textarea=(label,value="")=>\`<div class="mb-3"><label class="form-label">\${label}</label><textarea class="form-control" rows="3">\${value}</textarea></div>\`;
const check=(label,checked=false)=>\`<div class="form-check mb-3"><input class="form-check-input" type="checkbox" \${checked?"checked":""}><label class="form-check-label">\${label}</label></div>\`;
const file=(label)=>\`<div class="mb-3"><label class="form-label">\${label}</label><input type="file" class="form-control"></div>\`;

function navbar(role){
  let links="";
  if(role==="employee"){
    links=[
      ["/employee","Панель сотрудника"],["/consumers","Потребители"],["/users","Пользователи"],
      ["/billing","Биллинг"],["/analytics","Аналитика"],["/operations","Эксплуатация"]
    ].map(x=>A(x[0],x[1],"nav-link")).join("");
    links+=A("/login","Выйти","nav-link");
  } else if(role==="consumer"){
    links=[
      ["/consumer","Личный кабинет"],["/reading/new","Передать показание"],["/applications","Мои заявки"]
    ].map(x=>A(x[0],x[1],"nav-link")).join("");
    links+=A("/login","Выйти","nav-link");
  } else {
    links=A("/login","Войти","nav-link");
  }
  return \`<nav class="navbar navbar-expand-lg navbar-dark bg-dark"><div class="container">
    \${A("/home","EnergoCheck","navbar-brand")}
    <div class="navbar-nav ms-auto align-items-lg-center">\${links}</div>
  </div></nav>\`;
}

function layout(role,body){
  return navbar(role)+\`<main class="screen-container">\${body}</main><div class="footer-spacer"></div>\`;
}
const title=(h,p="")=>\`<div class="screen-title"><h1 class="h3 mb-1">\${h}</h1>\${p?\`<p class="text-muted mb-0">\${p}</p>\`:""}</div>\`;
function formCard(titleText, fields, primary, back, wide=false, noteHtml=""){
  return \`<div class="\${wide?"form-card-wide":"form-card"}"><div class="card shadow-sm border-0"><div class="card-body p-4">
    <h1 class="h3 mb-3">\${titleText}</h1>\${noteHtml}
    <form>\${fields.join("")}
      <div class="d-flex flex-wrap gap-2"><button type="button" class="btn btn-primary">\${primary}</button>
      \${back?B(back,"Назад","btn btn-outline-secondary"):""}</div>
    </form>
  </div></div></div>\`;
}
function table(headers, rows){
  return \`<div class="table-responsive"><table class="table table-hover align-middle"><thead><tr>\${headers.map(h=>\`<th>\${h}</th>\`).join("")}</tr></thead><tbody>\${rows.map(r=>\`<tr>\${r.map(c=>\`<td>\${c}</td>\`).join("")}</tr>\`).join("")}</tbody></table></div>\`;
}

function home(){
  return layout("employee", \`
    \${title("EnergoCheck","Система автоматизации учёта электроэнергии")}
    <div class="row g-3 mb-4">
      \${[["Потребители","3"],["Счета","3"],["Оплачено","1"],["Поступления","330 ₽"]].map(x=>\`<div class="col-md-3"><div class="card home-stat shadow-sm border-0"><div class="card-body"><div class="text-muted">\${x[0]}</div><div class="summary-number">\${x[1]}</div></div></div></div>\`).join("")}
    </div>
    <div class="row g-4">
      <div class="col-lg-7"><div class="card shadow-sm border-0"><div class="card-body">
        <h2 class="h5 mb-3">Ключевые возможности</h2>
        <ul class="mb-0"><li>Учёт потребителей и приборов</li><li>Передача показаний и OCR</li><li>Начисления и платежи</li><li>Аномалии, ремонты и аналитика</li></ul>
      </div></div></div>
      <div class="col-lg-5"><div class="card shadow-sm border-0"><div class="card-body">
        <h2 class="h5 mb-3">Уведомления</h2><div class="alert alert-info mb-0">Новые уведомления отображаются здесь.</div>
      </div></div></div>
    </div>\`);
}

function login(){
  return navbar("")+\`<main class="screen-container"><div class="form-card"><div class="card shadow-sm border-0"><div class="card-body p-4">
    <h1 class="h3 mb-4">Вход в EnergoCheck</h1>
    <form id="loginForm">
      \${input("Логин","consumer_demo")}\${input("Пароль","12345678Test!","password")}
      <button class="btn btn-primary" type="submit">Войти</button>
    </form>
    <p class="text-muted small mt-3 mb-0">Для панели сотрудника введите employee_demo.</p>
  </div></div></div></main>\`;
}

function employee(){
  const actions=[
    ["Создание",[["/consumer/new","Новый потребитель","ФИО · Лицевой счёт · Адрес"],["/supply-object/new","Новый объект","Потребитель · Адрес · Тип объекта"],["/contract/new","Новый договор","Потребитель · Объект · Номер договора"],["/meter/new","Новый прибор учёта","Объект · Серийный номер · Дата установки"]]],
    ["Разделы",[["/users","Пользователи","Логины · Создание доступа · Смена пароля"],["/anomalies","Аномалии","Сравнение расхода · Фото · Решения"],["/ocr","Проверка OCR","Выбор прибора · Загрузка фото · Результат"],["/operations","Ремонты и подключения","Объекты сети · Ремонты · Заявки"],["/analytics","Аналитика и отчёты","Потребление · Платежи · Энергобаланс"]]]
  ];
  return layout("employee",\`
    <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-4">
      <div><h1 class="h3 mb-1">Панель сотрудника</h1><p class="text-muted mb-0">Операции по учёту и обслуживанию абонентов</p></div>
      <div class="d-flex gap-2">\${B("/reading/review","Показания на проверке (1)")} \${B("/home","На главную","btn btn-outline-secondary")}</div>
    </div>
    <div class="employee-grid mb-4">
      <div class="card dashboard-card"><div class="card-body"><h2 class="h5 mb-3">Активные потребители</h2>
        <div class="list-group">\${DEMO.consumers.map(c=>A("/consumers/detail",\`<span>\${c.name}</span><span class="text-muted float-end">\${c.account}</span>\`,"list-group-item list-group-item-action")).join("")}</div>
      </div></div>
      <div class="card dashboard-card"><div class="card-body"><h2 class="h5 mb-3">Непогашенные счета</h2>
        <div class="border rounded p-2 mb-2"><strong>Иван Иванов</strong><div class="small text-muted">09.2026 · 330 ₽</div></div>
        <div class="border rounded p-2"><strong>Алексей Смирнов</strong><div class="small text-muted">09.2026 · 497 ₽</div></div>
      </div></div>
    </div>
    \${actions.map(group=>\`<h2 class="h5 mt-4">\${group[0]}</h2><div class="action-grid mb-4">\${group[1].map(a=>\`<div class="card dashboard-card"><div class="card-body d-flex flex-column"><h3 class="h6">\${a[1]}</h3><p class="text-muted small flex-grow-1">\${a[2]}</p>\${B(a[0],a[1].includes("Новый")?"Открыть форму":"Открыть раздел","btn btn-primary align-self-start")}</div></div>\`).join("")}</div>\`).join("")}
  \`);
}

function consumer(){
  const invoices=[
    ["№12","09.2026","330.00 ₽","Выставлен",B("/billing/pay","Оплатить (демо)","btn btn-sm btn-success")+" "+B("/billing","Счёт PDF","btn btn-sm btn-outline-primary")],
    ["№11","08.2026","310.00 ₽","Оплачен",B("/billing","Счёт PDF","btn btn-sm btn-outline-primary")]
  ];
  return layout("consumer",\`
    <div class="d-flex flex-wrap justify-content-between align-items-center mb-4">
      <div><h1 class="h3 mb-1">Кабинет потребителя</h1><p class="text-muted mb-0">Иван Иванов · A-1001</p></div>
      <div class="d-flex gap-2">\${B("/billing/reconciliation","Акт сверки","btn btn-outline-primary")} \${B("/reading/new","Передать показание")} \${B("/applications","Техприсоединение","btn btn-outline-secondary")}</div>
    </div>
    <div class="card shadow-sm border-0 mb-4"><div class="card-body"><h2 class="h5">Мои счета</h2>\${table(["Счёт","Период","Сумма","Статус","Действия"],invoices)}</div></div>
    <div class="row g-4">
      <div class="col-lg-7"><div class="card shadow-sm border-0"><div class="card-body"><h2 class="h5">Последние подтверждённые показания</h2>
        \${table(["Дата","Прибор","Показание"],[["25.09.2026","M-0001","1360.000 кВт·ч"],["25.08.2026","M-0001","1320.000 кВт·ч"],["25.07.2026","M-0001","1280.000 кВт·ч"]])}
      </div></div></div>
      <div class="col-lg-5"><div class="card shadow-sm border-0"><div class="card-body"><h2 class="h5">Уведомления</h2><div class="alert alert-info">Счёт за сентябрь сформирован.</div></div></div></div>
    </div>\`);
}

function consumerList(){
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><h1 class="h3 mb-0">Потребители</h1>\${B("/employee","На главную","btn btn-outline-secondary")}</div>
    <form class="row g-2 mb-4"><div class="col"><input class="form-control" placeholder="ФИО, лицевой счёт или адрес"></div><div class="col-auto"><button class="btn btn-primary" type="button">Найти</button></div><div class="col-auto">\${B("/consumers","Сбросить","btn btn-outline-secondary")}</div></form>
    <div class="card shadow-sm border-0"><div class="card-body">\${table(["ФИО","Лицевой счёт","Адрес","Договор","Статус",""],DEMO.consumers.map(c=>[c.name,c.account,c.address,c.contract,'<span class="badge text-bg-success">Активен</span>',B("/consumers/detail","Подробнее","btn btn-sm btn-outline-primary")]))}</div></div>\`);
}

function consumerDetail(){
  const c=DEMO.consumers[0];
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><div><h1 class="h3 mb-1">\${c.name}</h1><p class="text-muted mb-0">Лицевой счёт: \${c.account}</p></div>
      <div class="d-flex gap-2">\${B("/consumer/edit","Изменить")} \${B("/billing/reconciliation","Акт сверки","btn btn-outline-primary")} \${B("/consumers","К списку","btn btn-outline-secondary")}</div></div>
    <div class="row g-3 mb-4">
      <div class="col-md-6"><div class="card"><div class="card-body"><h2 class="h6">Объекты потребления</h2><p class="mb-1">\${c.address} — \${A("/supply-object/edit","Изменить")}</p></div></div></div>
      <div class="col-md-6"><div class="card"><div class="card-body"><h2 class="h6">Договоры</h2><p class="mb-1">\${c.contract} — \${A("/contract/edit","Изменить")}</p></div></div></div>
      <div class="col-12"><div class="card"><div class="card-body"><h2 class="h6">Приборы учёта</h2><p class="mb-1">\${c.meter} — Активен — \${A("/meter/edit","Изменить")}</p></div></div></div>
    </div>
    <div class="row g-4"><div class="col-md-6"><div class="card shadow-sm border-0 h-100"><div class="card-body"><h2 class="h5 mb-3">Данные абонента</h2>
      <ul class="list-group list-group-flush"><li class="list-group-item"><strong>Адрес:</strong> \${c.address}</li><li class="list-group-item"><strong>Телефон:</strong> Не указан</li><li class="list-group-item"><strong>Договор:</strong> \${c.contract}</li><li class="list-group-item"><strong>Тариф:</strong> \${c.tariff} ₽/кВт·ч</li><li class="list-group-item"><strong>Статус:</strong> Активен</li></ul>
      <div class="mt-3">\${B("/reading/new","Добавить показание")} \${B("/reading/photo","Фото показания","btn btn-outline-primary")}</div>
    </div></div></div>
    <div class="col-md-6"><div class="card shadow-sm border-0 h-100"><div class="card-body"><h2 class="h5 mb-3">Последние подтверждённые показания</h2>
      \${table(["Дата","Показание"],[["25.09.2026","1360.000 кВт·ч"],["25.08.2026","1320.000 кВт·ч"],["25.07.2026","1280.000 кВт·ч"]])}
    </div></div></div></div>\`);
}

function consumerForm(edit=false){
  return layout("employee",formCard(edit?"Изменить потребителя":"Новый потребитель",[
    select("Существующая учётная запись",["—","consumer_demo"]),
    ...(edit?[]:[input("Новый логин"),input("Пароль нового пользователя","","password")]),
    input("Лицевой счёт",edit?"A-1001":""),input("ФИО",edit?"Иван Иванов":""),input("Адрес",edit?"ул. Лесная, 10":""),
    input("Контактный телефон"),input("Номер договора",edit?"K-1001":""),input("Тариф, ₽/кВт·ч",edit?"5.50":""),check("Активен",true)
  ],"Сохранить","/consumers",true,edit?\`<div class="mb-3">\${B("/catalogue/delete","Удалить","btn btn-outline-danger")}</div>\`:""));
}

function supplyObjectForm(edit=false){
  return layout("employee",formCard(edit?"Изменить объект":"Новый объект",[
    select("Потребитель",DEMO.consumers.map(c=>c.name+" · "+c.account),"Иван Иванов · A-1001"),
    input("Адрес",edit?"ул. Лесная, 10":""),input("Тип объекта",edit?"Квартира":""),input("Площадь, м²",edit?"54.20":""),
    input("Количество проживающих",edit?"2":""),select("Статус",["Активен","Неактивен"],"Активен")
  ],"Сохранить","/employee",false,edit?\`<div class="mb-3">\${B("/catalogue/delete","Удалить","btn btn-outline-danger")}</div>\`:""));
}
function contractForm(edit=false){
  return layout("employee",formCard(edit?"Изменить договор":"Новый договор",[
    select("Потребитель",DEMO.consumers.map(c=>c.name+" · "+c.account),"Иван Иванов · A-1001"),
    select("Объект потребления",["ул. Лесная, 10"],"ул. Лесная, 10"),input("Номер договора",edit?"K-1001":""),
    input("Дата начала",edit?"2026-01-01":"","date"),input("Дата окончания","","date"),select("Статус",["Действует","Завершён"],"Действует")
  ],"Сохранить","/employee",false,edit?\`<div class="mb-3">\${B("/catalogue/delete","Удалить","btn btn-outline-danger")}</div>\`:""));
}
function meterForm(edit=false){
  return layout("employee",formCard(edit?"Изменить прибор учёта":"Новый прибор учёта",[
    select("Объект потребления",["ул. Лесная, 10"],"ул. Лесная, 10"),input("Серийный номер",edit?"M-0001":""),
    input("Модель",edit?"Демо-Счетчик":""),input("Тип прибора"),input("Дата установки",edit?"2026-01-01":"","date"),
    input("Показание при вводе"),input("Коэффициент","1.000"),input("Количество фаз","1"),select("Статус",["Активен","Неактивен"],"Активен")
  ],"Сохранить","/employee",true,edit?\`<div class="mb-3">\${B("/catalogue/delete","Удалить","btn btn-outline-danger")}</div>\`:""));
}

function readingForm(photo=false,employeeMode=false){
  const fields=[select("Прибор учёта",["M-0001"],"M-0001"),input("Дата показания","2026-09-25","date")];
  fields.push(photo?file("Фотография счётчика"):input("Показание, кВт·ч","1360.000","number"));
  const body=formCard(photo?(employeeMode?"Распознавание показания":"Показание по фотографии"):(employeeMode?"Добавить показание":"Передать показание"),fields,photo?(employeeMode?"Распознать":"Распознать и отправить"):(employeeMode?"Сохранить":"Передать"),employeeMode?"/consumers/detail":"/consumer",false,
    photo?'<p class="text-muted">Сфотографируйте дисплей и полный серийный номер выбранного счётчика.</p>':(employeeMode?"":\`<div class="mb-3">\${B("/reading/photo","Передать по фото","btn btn-outline-primary")}</div>\`));
  return layout(employeeMode?"employee":"consumer",body);
}

function readingReview(){
  return layout("employee",\`\${title("Проверка показаний")}
    <div class="card border-0 shadow-sm mb-3"><div class="card-body">
      <div class="d-flex justify-content-between"><div><h2 class="h5 mb-1">Иван Иванов</h2><p class="text-muted">09.12.2026 · Прибор M-0001</p><p><strong>OCR:</strong> 1360.000 кВт·ч · уверенность 0.64</p></div><span class="badge text-bg-warning align-self-start">Ожидает проверки</span></div>
      <div class="mock-photo mb-3">Фото счётчика</div>
      <form>\${input("Исправленное показание, кВт·ч","1360.000","number")}\${textarea("Комментарий сотрудника")}
        <button class="btn btn-success" type="button">Подтвердить</button> <button class="btn btn-outline-danger" type="button">Отклонить</button>
      </form>
    </div></div>\`);
}

function ocrCheck(){
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><div><h1 class="h3 mb-1">Проверка OCR</h1><p class="text-body-secondary mb-0">Тестовое распознавание без сохранения показания.</p></div>\${B("/employee","Панель сотрудника","btn btn-outline-secondary")}</div>
    <div class="row g-3"><section class="col-lg-5"><form class="card card-body border-0 shadow-sm">\${select("Прибор для сравнения",["Без предыдущего показания","M-0001"],"M-0001")}\${file("Фотография счётчика")}<button class="btn btn-primary align-self-start" type="button">Распознать</button></form></section>
    <section class="col-lg-7"><div class="card card-body border-0 shadow-sm"><h2 class="h5">Результат проверки</h2><dl class="row"><dt class="col-sm-6">Распознанное показание</dt><dd class="col-sm-6">1360.000 кВт·ч</dd><dt class="col-sm-6">Уверенность OCR</dt><dd class="col-sm-6">64%</dd><dt class="col-sm-6">Порог автоподтверждения</dt><dd class="col-sm-6">75%</dd><dt class="col-sm-6">Предыдущее значение</dt><dd class="col-sm-6">1320.000 кВт·ч · M-0001</dd></dl><p><span class="badge text-bg-warning">Ручная проверка при отправке</span></p><div class="mock-photo">Фотография для проверки OCR</div></div></section></div>\`);
}

function anomalies(){
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><h1 class="h3 mb-0">Аномалии потребления</h1>\${B("/employee","Панель сотрудника","btn btn-outline-secondary")}</div>
    <div class="card shadow-sm border-0"><div class="card-body">
      <div class="d-flex justify-content-between"><div><h2 class="h5">Алексей Смирнов</h2><p class="text-muted">A-1003 · M-0003</p></div><span class="badge text-bg-warning">На проверке</span></div>
      <div class="row g-3">
        <div class="col-md-6"><h3 class="h6">Показания и расход</h3><p>Предыдущее: 3200 кВт·ч<br>Текущее: 3412 кВт·ч<br><strong>Расход: 212 кВт·ч</strong></p><h3 class="h6">Сравнение с недавним расходом</h3><p>Среднее: 56 кВт·ч · отклонение ×3,79</p></div>
        <div class="col-md-6"><h3 class="h6">ML-анализ</h3><p>IsolationForest отметил запись как аномальную.</p><div class="mock-photo">Источник показания / фото</div></div>
      </div>
      <hr><form>\${input("Ожидаемое значение","3270.000")}\${input("Значение","3412.000")}\${textarea("Причина исправления","Проверка сотрудником")}<button class="btn btn-primary" type="button">Сохранить исправление</button> <button class="btn btn-success" type="button">Подтвердить аномалию</button> <button class="btn btn-outline-danger" type="button">Отклонить</button></form>
    </div></div>\`);
}

function users(){
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><h1 class="h3 mb-0">Пользователи</h1><div>\${B("/users/new","Создать доступ")} \${B("/employee","Панель сотрудника","btn btn-outline-secondary")}</div></div>
    <div class="card shadow-sm border-0"><div class="card-body">\${table(["Потребитель","Лицевой счёт","Логин","Действия"],DEMO.consumers.map((c,i)=>[c.name,c.account,i===0?"consumer_demo":"consumer_"+c.account.toLowerCase().replace("-","_"),B("/users/login","Изменить логин","btn btn-sm btn-outline-primary")+" "+B("/users/password","Задать новый пароль","btn btn-sm btn-outline-secondary")]))}</div></div>\`);
}
function accessForm(kind){
  let fields,titleText;
  if(kind==="new"){titleText="Создать доступ";fields=[input("Логин"),input("Пароль","","password"),input("Подтверждение пароля","","password")];}
  else if(kind==="login"){titleText="Изменить логин";fields=[input("Логин","consumer_demo")];}
  else {titleText="Задать новый пароль";fields=[input("Новый пароль","","password"),input("Подтверждение нового пароля","","password")];}
  return layout("employee",formCard(titleText,fields,"Сохранить","/users",false,'<p>Иван Иванов · Лицевой счёт A-1001</p>'));
}

function billing(){
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><h1 class="h3 mb-0">Биллинг</h1><div>\${B("/billing/auto","Автоматическое начисление")} \${B("/billing/manual","Ручной счёт","btn btn-outline-primary")} \${B("/billing/tariff","Новый тариф","btn btn-outline-primary")} \${B("/employee","На главную","btn btn-outline-secondary")}</div></div>
    <div class="card shadow-sm border-0"><div class="card-body">\${table(["Потребитель","Период","Начислено","Оплачено","Статус","Документ"],[
      ["Иван Иванов","09.2026","330.00 ₽","0.00 ₽","Выставлен",'<button class="btn btn-sm btn-outline-primary">PDF</button>'],
      ["Мария Петрова","09.2026","384.40 ₽","384.40 ₽","Оплачен",'<button class="btn btn-sm btn-outline-primary">PDF</button>'],
      ["Алексей Смирнов","09.2026","497.00 ₽","0.00 ₽","Выставлен",'<button class="btn btn-sm btn-outline-primary">PDF</button>']
    ])}</div></div>\`);
}
function invoiceManual(){
  return layout("employee",formCard("Создать счёт",[
    select("Потребитель",DEMO.consumers.map(c=>c.name),DEMO.consumers[0].name),input("Расчётный период","09.2026"),input("Предыдущее показание, кВт·ч","1320.000"),input("Текущее показание, кВт·ч","1360.000"),input("Оплатить до","2026-10-20","date")
  ],"Сохранить","/billing"));
}
function invoiceAuto(){
  return layout("employee",formCard("Автоматическое начисление",[
    select("Договор",["K-1001 · Иван Иванов","K-1002 · Мария Петрова","K-1003 · Алексей Смирнов"],"K-1001 · Иван Иванов"),
    input("Начало периода","2026-08-25","date"),input("Конец периода","2026-09-25","date"),input("Оплатить до","2026-10-20","date"),
    select("Тариф (если не выбран — определяется автоматически)",["—","Демо-тариф 2026"],"Демо-тариф 2026")
  ],"Рассчитать и открыть PDF","/billing",false,'<p class="text-muted">Счёт рассчитывается по подтверждённым показаниям прибора и действующему тарифу.</p>'));
}
function payment(){
  return layout("consumer",formCard("Оплата счёта",[input("Сумма оплаты, ₽","330.00","number")],"Оплатить (демо)","/consumer",false,'<div class="alert alert-warning">Учебная имитация оплаты. Реальные банковские операции не выполняются.</div><p class="text-muted">Счёт №12 · Иван Иванов · Начислено: 330.00 ₽</p>'));
}
function tariff(){
  return layout("employee",formCard("Новый тариф",[input("Название тарифа","Демо-тариф 2026"),input("Стоимость, ₽/кВт·ч","6.20","number"),input("Действует с","2026-01-01","date"),input("Действует по","","date"),check("Активен",true)],"Сохранить тариф","/billing"));
}
function reconciliation(){
  return layout(location.hash.includes("consumer")?"consumer":"employee",formCard("Акт сверки",[input("С","2026-01-01","date"),input("По","2026-09-30","date")],"Сформировать PDF","/consumer",false,'<p class="text-muted">Иван Иванов · A-1001</p>'));
}

function analytics(){
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><h1 class="h3 mb-0">Аналитика</h1>\${B("/employee","Назад","btn btn-outline-secondary")}</div>
    <div class="d-flex flex-wrap gap-2 mb-4">\${B("/analytics/consumption","Потребление")} \${B("/analytics/payments","Платежи","btn btn-outline-primary")} \${B("/analytics/balance","Рассчитать энергобаланс","btn btn-outline-primary")}</div>
    <div class="card shadow-sm border-0"><div class="card-body"><h2 class="h5">Последние энергобалансы</h2>\${table(["Период","Поступило","Учтено","Потери","Доля потерь",""],[
      ["01.09.2026–30.09.2026","5000 кВт·ч","4810 кВт·ч","190 кВт·ч","3.8%",B("/analytics/balance/delete","Удалить","btn btn-sm btn-outline-danger")]
    ])}</div></div>\`);
}
function periodFormPage(kind){
  const employee=true;
  const titleText=kind==="consumption"?"Отчёт по потреблению":"Эффективность сбора платежей";
  const extra=kind==="consumption"?'<button class="btn btn-outline-secondary ms-2" type="button">CSV</button>':"";
  return layout("employee",\`<div class="form-card"><div class="card shadow-sm border-0"><div class="card-body p-4"><h1 class="h3 mb-3">\${titleText}</h1><form>\${input("С","2026-01-01","date")}\${input("По","2026-09-30","date")}<button class="btn btn-primary" type="button">Сформировать</button>\${extra} \${B("/analytics","Назад","btn btn-outline-secondary")}</form></div></div></div>\`);
}
function balanceForm(){
  return layout("employee",formCard("Расчёт энергобаланса",[input("С","2026-09-01","date"),input("По","2026-09-30","date"),input("Поступило в сеть, кВт·ч","5000.000","number")],"Рассчитать","/analytics"));
}
function balanceDelete(){
  return layout("employee",\`<div class="delete-card"><div class="card shadow-sm border-0"><div class="card-body p-4"><h1 class="h3 mb-3">Удалить расчёт энергобаланса?</h1><p>Расчёт за период 01.09.2026–30.09.2026 будет удалён.</p>\${B("/analytics","Отмена","btn btn-outline-secondary")} <button class="btn btn-danger" type="button">Удалить расчёт</button></div></div></div>\`);
}

function operations(){
  return layout("employee",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><h1 class="h3 mb-0">Эксплуатация сети</h1><div>\${B("/operations/repair","Новый ремонт")} \${B("/operations/network","Новый объект сети","btn btn-outline-primary")} \${B("/employee","Назад","btn btn-outline-secondary")}</div></div>
    <div class="card shadow-sm border-0 mb-4"><div class="card-body"><h2 class="h5">Ремонты</h2>\${table(["Объект","Работа","Период","Приоритет","Статус"],[["ТП-17","Плановое обслуживание","15–16.12.2026","Средний","Запланирован"]])}</div></div>
    <div class="card shadow-sm border-0"><div class="card-body"><h2 class="h5">Заявки на технологическое присоединение</h2>\${table(["№","Потребитель","Адрес","Мощность","Статус",""],[["7","Иван Иванов","ул. Лесная, 15","15 кВт","На рассмотрении",B("/applications/review","Рассмотреть","btn btn-sm btn-primary")]])}</div></div>\`);
}
function networkForm(){
  return layout("employee",formCard("Новый объект сети",[input("Название"),input("Адрес"),input("Тип объекта"),select("Статус",["В эксплуатации","На ремонте","Отключён"],"В эксплуатации")],"Сохранить","/operations"));
}
function repairForm(){
  return layout("employee",formCard("Новый ремонт",[select("Сетевой объект",["ТП-17"],"ТП-17"),input("Название ремонта"),textarea("Описание"),input("Плановое начало","","date"),input("Плановое окончание","","date"),select("Приоритет",["Низкий","Средний","Высокий"],"Средний"),input("Ответственный")],"Сохранить","/operations",true));
}
function applications(){
  return layout("consumer",\`
    <div class="d-flex justify-content-between align-items-center mb-4"><h1 class="h3 mb-0">Мои заявки</h1><div>\${B("/applications/new","Новая заявка")} \${B("/consumer","Назад","btn btn-outline-secondary")}</div></div>
    <div class="card shadow-sm border-0"><div class="card-body"><div class="border rounded p-3"><div class="d-flex justify-content-between"><strong>Заявка №7</strong><span class="badge text-bg-warning">На рассмотрении</span></div><div class="text-muted">15 кВт · ул. Лесная, 15</div></div></div></div>\`);
}
function applicationForm(){
  return layout("consumer",formCard("Заявка на технологическое присоединение",[input("Запрашиваемая мощность, кВт","","number"),input("Адрес подключения"),textarea("Комментарий")],"Подать заявку","/applications",false,'<p class="text-muted">Расчёт стоимости носит учебный, упрощённый характер.</p>'));
}
function applicationReview(){
  return layout("employee",formCard("Заявка №7",[select("Статус",["На рассмотрении","Одобрена","Отклонена"],"На рассмотрении"),input("Расчётная стоимость, ₽","","number"),textarea("Технические условия"),textarea("Комментарий к решению")],"Сохранить решение","/operations",false,'<p class="text-muted">Иван Иванов · 15 кВт · ул. Лесная, 15</p>'));
}
function catalogueDelete(){
  return layout("employee",\`<div class="delete-card"><div class="card shadow-sm border-0"><div class="card-body p-4"><h1 class="h3 mb-3">Удалить запись?</h1><p>Удаление справочной записи выполняется только после подтверждения.</p>\${B("/consumers/detail","К редактированию","btn btn-outline-secondary")} \${B("/employee","Отмена","btn btn-outline-secondary")} <button class="btn btn-danger" type="button">Удалить запись</button></div></div></div>\`);
}

const routes = {
  "/home":home,"/login":login,"/employee":employee,"/consumer":consumer,
  "/consumers":consumerList,"/consumers/detail":consumerDetail,"/consumer/new":()=>consumerForm(false),"/consumer/edit":()=>consumerForm(true),
  "/supply-object/new":()=>supplyObjectForm(false),"/supply-object/edit":()=>supplyObjectForm(true),
  "/contract/new":()=>contractForm(false),"/contract/edit":()=>contractForm(true),
  "/meter/new":()=>meterForm(false),"/meter/edit":()=>meterForm(true),
  "/reading/new":()=>readingForm(false,false),"/reading/photo":()=>readingForm(true,false),
  "/reading/employee":()=>readingForm(false,true),"/reading/employee-photo":()=>readingForm(true,true),"/reading/review":readingReview,
  "/ocr":ocrCheck,"/anomalies":anomalies,"/users":users,"/users/new":()=>accessForm("new"),"/users/login":()=>accessForm("login"),"/users/password":()=>accessForm("password"),
  "/billing":billing,"/billing/manual":invoiceManual,"/billing/auto":invoiceAuto,"/billing/pay":payment,"/billing/tariff":tariff,"/billing/reconciliation":reconciliation,
  "/analytics":analytics,"/analytics/consumption":()=>periodFormPage("consumption"),"/analytics/payments":()=>periodFormPage("payments"),"/analytics/balance":balanceForm,"/analytics/balance/delete":balanceDelete,
  "/operations":operations,"/operations/network":networkForm,"/operations/repair":repairForm,
  "/applications":applications,"/applications/new":applicationForm,"/applications/review":applicationReview,
  "/catalogue/delete":catalogueDelete
};

function currentPath(){return location.hash.replace(/^#/,"")||"/login";}
function render(){
  const path=currentPath();
  const fn=routes[path]||login;
  document.getElementById("app").innerHTML=fn();
  const form=document.getElementById("loginForm");
  if(form){
    form.addEventListener("submit",e=>{
      e.preventDefault();
      const username=form.querySelector('input[type="text"]').value.trim();
      location.hash=username==="employee_demo"?"/employee":"/consumer";
    });
  }
  window.scrollTo(0,0);
}
window.addEventListener("hashchange",render);
render();
