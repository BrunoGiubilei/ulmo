/* Ulmo - interface do mapa, cidades, pontos e avisos. Sem build; só Leaflet. */
(function () {
  'use strict';

  const LIMITES = [[-24.5, -54.0], [-19.505, -46.5075]];
  const mapa = L.map('mapa', {
    center: [-20.9169, -46.9914],
    zoom: 8,
    minZoom: 4,
    maxZoom: 13,
  });
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 13,
    attribution: 'Mapa © OpenStreetMap · Radar © IPMet/UNESP',
  }).addTo(mapa);

  // panes para controlar a ordem: satélite abaixo do radar, acumulado acima
  mapa.createPane('sat');
  mapa.getPane('sat').style.zIndex = 350;
  mapa.createPane('acum');
  mapa.getPane('acum').style.zIndex = 450;

  const $ = (id) => document.getElementById(id);
  const fmt = (v, casas = 1) => Number(v).toFixed(casas).replace('.', ',');

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function nomeCidade(s) {
    const minusculas = { da: 1, de: 1, do: 1, das: 1, dos: 1, e: 1 };
    return String(s).toLowerCase().split(/\s+/).map((p, i) => (
      i > 0 && minusculas[p] ? p : p.charAt(0).toUpperCase() + p.slice(1))).join(' ');
  }

  let quadros = [];
  let indice = 0;
  let opacidade = 0.8;
  let tocando = false;
  let timer = null;
  let marcador = null;
  let estado = null;
  let chave = null;
  let camadaSat = null, camadaAcum = null, urlSat = null, urlAcum = null;
  let versaoCarregada = null, registro = null, recarregarAoAtivar = false;
  let timerBusca = null, timerAviso = null;

  /* ------------------------------------------------------------ radar */
  function montaQuadros(dados) {
    quadros.forEach((q) => { if (mapa.hasLayer(q.camada)) mapa.removeLayer(q.camada); });
    quadros = [];
    dados.quadros.forEach((q) => quadros.push({ url: q.url, rotulo: `${q.hora} · observado` }));
    dados.previsao.forEach((p) => quadros.push({ url: p.url, rotulo: `${p.hora} · previsão +${p.minutos} min` }));
    quadros.forEach((q) => {
      q.camada = L.imageOverlay(q.url, LIMITES, { opacity: opacidade, interactive: false });
    });
    $('tempo').max = Math.max(quadros.length - 1, 0);
  }

  function mostra(i) {
    if (!quadros.length) return;
    indice = (i + quadros.length) % quadros.length;
    quadros.forEach((q, k) => {
      if (k === indice) {
        if (!mapa.hasLayer(q.camada)) q.camada.addTo(mapa);
        q.camada.setOpacity(opacidade);
        q.camada.bringToFront();
      } else if (mapa.hasLayer(q.camada)) {
        mapa.removeLayer(q.camada);
      }
    });
    $('tempo').value = indice;
    $('rotulo-tempo').textContent = quadros[indice].rotulo;
  }

  function para() {
    tocando = false;
    $('tocar').textContent = '▶';
    if (timer) { clearInterval(timer); timer = null; }
  }

  function alterna() {
    if (tocando) { para(); return; }
    if (quadros.length < 2) return;
    tocando = true;
    $('tocar').textContent = '⏸';
    timer = setInterval(() => mostra(indice + 1), 700);
  }

  $('tocar').addEventListener('click', alterna);
  $('anterior').addEventListener('click', () => { para(); mostra(indice - 1); });
  $('proximo').addEventListener('click', () => { para(); mostra(indice + 1); });
  $('tempo').addEventListener('input', function () { para(); mostra(+this.value); });
  $('opacidade').addEventListener('input', function () {
    opacidade = this.value / 100;
    if (quadros[indice]) quadros[indice].camada.setOpacity(opacidade);
  });

  /* ------------------------------------------------------------ camadas extras */
  function alternaCamada(idCaixa, url, pane, opac) {
    const ligado = $(idCaixa).checked;
    let camada = pane === 'sat' ? camadaSat : camadaAcum;
    if (ligado && url) {
      if (!camada) camada = L.imageOverlay(url, LIMITES, { pane, opacity: opac, interactive: false });
      if (!mapa.hasLayer(camada)) camada.addTo(mapa);
    } else if (camada && mapa.hasLayer(camada)) {
      mapa.removeLayer(camada);
    }
    if (pane === 'sat') camadaSat = camada; else camadaAcum = camada;
  }

  function aplicaExtras() {
    alternaCamada('alternar-sat', urlSat, 'sat', 0.5);
    alternaCamada('alternar-acum', urlAcum, 'acum', 0.7);
  }

  function preparaExtras(dados) {
    const sat = dados.satelite ? dados.satelite.url : null;
    const acum = dados.acumulado ? dados.acumulado.url : null;
    if (sat !== urlSat) {
      if (camadaSat) { mapa.removeLayer(camadaSat); camadaSat = null; }
      urlSat = sat;
    }
    if (acum !== urlAcum) {
      if (camadaAcum) { mapa.removeLayer(camadaAcum); camadaAcum = null; }
      urlAcum = acum;
    }
    $('rotulo-extras').textContent = [
      dados.satelite ? `satélite ${dados.satelite.hora}` : null,
      dados.acumulado ? `acumulado ${dados.acumulado.hora}` : null,
    ].filter(Boolean).join(' · ');
    aplicaExtras();
  }

  $('alternar-sat').addEventListener('change', aplicaExtras);
  $('alternar-acum').addEventListener('change', aplicaExtras);

  /* ------------------------------------------------------------ ponto */
  function criaMarcador(p) {
    if (marcador) { marcador.setLatLng([p.lat, p.lon]); return; }
    marcador = L.marker([p.lat, p.lon], { draggable: true }).addTo(mapa);
    marcador.on('dragend', async () => {
      const pos = marcador.getLatLng();
      let nome = null;
      try {
        const c = await (await fetch(`/api/cidades/proxima?lat=${pos.lat}&lon=${pos.lng}`)).json();
        if (c && c.nome) nome = `${c.nome}, ${c.uf}`;
      } catch (e) { /* segue com coordenadas */ }
      movePonto(pos.lat, pos.lng, nome);
    });
  }

  function pintaPonto(p) {
    if (!p || p.erro) {
      $('resumo').textContent = p ? p.erro : 'Sem dados para o ponto.';
      return;
    }
    $('nome-ponto').textContent = p.nome;
    const selo = $('selo-cobertura');
    selo.textContent = p.cobertura_ok
      ? `no alcance · ${p.distancia_km} km`
      : `${p.distancia_km} km do radar ${p.radar}`;
    selo.classList.toggle('ruim', !p.cobertura_ok);
    $('resumo').textContent = p.texto;
    let detalhe = `Agora: ${fmt(p.agora_mmh)} mm/h · pico previsto: ${fmt(p.pico_mmh)} mm/h`;
    if (typeof p.topo_c === 'number') detalhe += ` · topo de nuvem: ${p.topo_c} °C`;
    $('detalhe').textContent = detalhe;
    $('dica-nuvem').textContent = (typeof p.topo_c === 'number' && p.topo_c <= -30 && p.agora_mmh < 0.1)
      ? 'Nuvem alta e fria sobre o ponto, sem eco de radar: pode haver chuva fraca fora do alcance do radar.'
      : '';
    desenhaGrafico(p.serie);
    criaMarcador(p);
  }

  async function movePonto(lat, lon, nome) {
    const consulta = new URLSearchParams({ lat, lon });
    if (nome) consulta.set('nome', nome);
    try {
      const r = await fetch(`/api/ponto?${consulta}`);
      pintaPonto(await r.json());
      escondeSugestoes();
      $('busca').value = '';
      recarrega(false);
    } catch (e) {
      $('resumo').textContent = 'Não consegui consultar o ponto.';
    }
  }

  /* ------------------------------------------------------------ cidades */
  function escondeSugestoes() {
    $('sugestoes').hidden = true;
    $('sugestoes').innerHTML = '';
  }

  function mostraSugestoes(lista) {
    const caixa = $('sugestoes');
    if (!lista.length) { escondeSugestoes(); return; }
    caixa.innerHTML = '';
    lista.forEach((c) => {
      const li = document.createElement('li');
      const botao = document.createElement('button');
      botao.type = 'button';
      botao.innerHTML = `<strong>${esc(c.nome)}</strong> <span class="uf">${esc(c.uf)}</span>
        <span class="dist">${c.distancia_km} km de ${esc(c.radar)}</span>`;
      botao.addEventListener('click', () => movePonto(c.lat, c.lon, `${c.nome}, ${c.uf}`));
      li.appendChild(botao);
      caixa.appendChild(li);
    });
    caixa.hidden = false;
  }

  async function buscaCidades(termo) {
    try {
      const lista = await (await fetch(`/api/cidades?q=${encodeURIComponent(termo)}`)).json();
      mostraSugestoes(lista);
    } catch (e) { escondeSugestoes(); }
  }

  $('busca').addEventListener('input', function () {
    clearTimeout(timerBusca);
    const termo = this.value.trim();
    if (termo.length < 2) { escondeSugestoes(); return; }
    timerBusca = setTimeout(() => buscaCidades(termo), 200);
  });
  $('busca').addEventListener('keydown', (e) => { if (e.key === 'Escape') escondeSugestoes(); });

  $('gps').addEventListener('click', () => {
    if (!navigator.geolocation) { $('aviso-permissao').textContent = 'Este navegador não tem GPS.'; return; }
    $('gps').disabled = true;
    navigator.geolocation.getCurrentPosition(async (pos) => {
      $('gps').disabled = false;
      const lat = pos.coords.latitude, lon = pos.coords.longitude;
      let nome = 'Minha localização';
      try {
        const c = await (await fetch(`/api/cidades/proxima?lat=${lat}&lon=${lon}`)).json();
        if (c && c.nome) nome = `${c.nome}, ${c.uf}`;
      } catch (e) { /* segue com coordenadas */ }
      movePonto(lat, lon, nome);
    }, (erro) => {
      $('gps').disabled = false;
      const textos = { 1: 'Permissão de localização negada.', 2: 'Localização indisponível.', 3: 'O GPS demorou demais.' };
      $('aviso-permissao').textContent = textos[erro.code] || 'Não foi possível obter a localização.';
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
  });

  /* ------------------------------------------------------------ pontos salvos */
  async function postJson(url, dados) {
    const r = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(dados),
    });
    return r.json();
  }

  function pintaPontos(lista, ativoId) {
    const caixa = $('lista-pontos');
    caixa.innerHTML = '';
    if (!lista || !lista.length) {
      caixa.innerHTML = '<span class="miudo">Nenhum ponto salvo ainda.</span>';
      return;
    }
    lista.forEach((p) => {
      const chip = document.createElement('div');
      chip.className = 'chip' + (p.id === ativoId ? ' ativo' : '');
      chip.innerHTML = `
        <button class="chip-nome" type="button">${esc(p.nome)}</button>
        <button class="chip-sino" type="button" title="${p.monitorar ? 'Desligar aviso' : 'Ligar aviso'}">${p.monitorar ? '◉' : '○'}</button>
        <button class="chip-x" type="button" title="Remover ponto">×</button>`;
      chip.querySelector('.chip-nome').addEventListener('click', () => movePonto(p.lat, p.lon, p.nome));
      chip.querySelector('.chip-sino').addEventListener('click', async () => {
        await postJson('/api/pontos', { id: p.id, monitorar: p.monitorar ? 0 : 1 });
        recarrega(false);
      });
      chip.querySelector('.chip-x').addEventListener('click', async () => {
        await fetch(`/api/pontos?id=${p.id}`, { method: 'DELETE' });
        recarrega(false);
      });
      caixa.appendChild(chip);
    });
  }

  $('salvar-ponto').addEventListener('click', async () => {
    if (!estado || !estado.ponto || estado.ponto.erro) return;
    const nome = prompt('Nome do ponto:', estado.ponto.nome);
    if (!nome) return;
    await postJson('/api/pontos', { nome, lat: estado.ponto.lat, lon: estado.ponto.lon });
    recarrega(false);
  });

  /* ------------------------------------------------------------ gráficos */
  function preparaCanvas(canvas, proporcao) {
    const dpr = window.devicePixelRatio || 1;
    const W = Math.max(canvas.clientWidth, 240);
    const H = Math.round(W * proporcao);
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    canvas.style.height = `${H}px`;
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '11px system-ui, sans-serif';
    return { ctx, W, H };
  }

  function cor(taxa) {
    if (taxa < 0.1) return '#c9d6e2';
    if (taxa < 2) return '#66c2ff';
    if (taxa < 10) return '#2f9e44';
    if (taxa < 30) return '#f2c200';
    if (taxa < 60) return '#f08c00';
    return '#d6336c';
  }

  function desenhaGrafico(serie) {
    const canvas = $('grafico');
    const { ctx, W, H } = preparaCanvas(canvas, 0.39);
    const esq = 34, dir = 10, topo = 12, base = 24;
    const largura = W - esq - dir, altura = H - topo - base;
    const max = Math.max(1, ...serie.map((s) => s.p90));
    const passo = largura / serie.length;

    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = '#5b6b7c';
    ctx.strokeStyle = '#e3eaf1';
    for (let i = 0; i <= 2; i++) {
      const y = topo + altura * i / 2;
      ctx.beginPath(); ctx.moveTo(esq, y); ctx.lineTo(W - dir, y); ctx.stroke();
      ctx.fillText((max * (1 - i / 2)).toFixed(0), 4, y + 3);
    }

    serie.forEach((s, i) => {
      const x = esq + i * passo;
      const h = altura * s.mmh / max;
      ctx.fillStyle = cor(s.mmh);
      ctx.fillRect(x + 2, topo + altura - h, Math.max(passo - 4, 2), h);
      const h90 = altura * s.p90 / max;
      ctx.fillStyle = 'rgba(31,111,178,.15)';
      ctx.fillRect(x + 2, topo + altura - h90, Math.max(passo - 4, 2), h90 - h);
      if (i % 2 === 0) {
        ctx.fillStyle = '#5b6b7c';
        ctx.fillText(`${s.minutos}`, x + 2, H - 8);
      }
    });

    ctx.strokeStyle = '#e8590c';
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    serie.forEach((s, i) => {
      const x = esq + i * passo + passo / 2;
      const y = topo + altura * (1 - s.prob);
      if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
    });
    ctx.stroke();
    ctx.setLineDash([]);

    if (Math.max(...serie.map((s) => s.mmh)) < 0.1) {
      ctx.fillStyle = '#5b6b7c';
      ctx.font = '13px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('sem chuva prevista', esq + largura / 2, topo + altura / 2);
      ctx.textAlign = 'left';
    }
    ctx.fillStyle = '#5b6b7c';
    ctx.fillText('min', W - dir - 16, H - 8);
  }

  function desenhaHistorico(consultas) {
    const canvas = $('grafico-historico');
    if (!consultas.length) { canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height); return; }
    const { ctx, W, H } = preparaCanvas(canvas, 0.28);
    const esq = 28, dir = 8, topo = 8, base = 16;
    const largura = W - esq - dir, altura = H - topo - base;
    const dados = consultas.slice().reverse();
    const max = Math.max(1, ...dados.map((d) => d.agora_mmh || 0));
    ctx.clearRect(0, 0, W, H);
    ctx.strokeStyle = '#e3eaf1';
    ctx.beginPath(); ctx.moveTo(esq, topo); ctx.lineTo(esq, topo + altura);
    ctx.lineTo(W - dir, topo + altura); ctx.stroke();
    ctx.strokeStyle = '#1f6fb2';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    dados.forEach((d, i) => {
      const x = esq + largura * i / Math.max(dados.length - 1, 1);
      const y = topo + altura * (1 - (d.agora_mmh || 0) / max);
      if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
    });
    ctx.stroke();
    ctx.fillStyle = '#5b6b7c';
    ctx.fillText(fmt(max), 2, topo + 4);
    ctx.fillText('0', 2, topo + altura);
  }

  async function carregaHistorico(pontoId) {
    if (!pontoId) { $('cartao-historico').hidden = true; return; }
    try {
      const d = await (await fetch(`/api/historico?ponto_id=${pontoId}&limite=60`)).json();
      const c = d.consultas || [];
      $('cartao-historico').hidden = c.length === 0;
      $('historico-resumo').textContent = c.length ? `${c.length} consultas` : '';
      desenhaHistorico(c);
      $('lista-historico').innerHTML = c.slice(0, 5).map((x) => {
        const quando = `${x.criado_em.slice(8, 10)}/${x.criado_em.slice(5, 7)} ${x.criado_em.slice(11, 16)}`;
        return `<li>${quando} · ${fmt(x.agora_mmh)} mm/h · ${esc(x.texto || '')}</li>`;
      }).join('');
    } catch (e) { /* sem histórico agora */ }
  }

  /* ------------------------------------------------------------ alertas */
  function pintaAlertas(a, local) {
    const cartao = $('cartao-alertas');
    const grupos = (a && a.grupos) || [];
    if (!a || !a.ativo || !grupos.length) { cartao.hidden = true; return; }
    cartao.hidden = false;
    let html = local ? '<div class="aviso-alerta">Sua cidade aparece nos alertas do IPMet.</div>' : '';
    grupos.forEach((g) => {
      html += `<h3>${esc(g.tipo)}</h3><p>${g.cidades.map((c) => esc(nomeCidade(c))).join(', ')}</p>`;
    });
    $('alertas').innerHTML = html;
  }

  /* ------------------------------------------------------------ avisos */
  function mostraBotaoAviso() {
    const botao = $('ativar-avisos');
    if (!('Notification' in window)) { botao.hidden = true; return; }
    botao.hidden = Notification.permission === 'denied';
    $('rotulo-avisos').textContent = Notification.permission === 'granted'
      ? 'Avisos ligados neste navegador' : 'Avisar neste navegador';
  }

  async function verificaAviso() {
    if (!estado || !estado.ponto || estado.ponto.erro || Notification.permission !== 'granted') return;
    const p = estado.ponto;
    const agora = Date.now();
    let chaveEvento = null, textoAviso = null;
    if (p.agora_mmh >= 0.1 && p.fim_min != null && p.fim_min <= 15) {
      chaveEvento = `parando:${p.nome}:${Math.round((agora + p.fim_min * 60000) / 1800000)}`;
      textoAviso = `A chuva em ${p.nome} deve parar em ~${p.fim_min} min.`;
    } else if (p.agora_mmh < 0.1 && p.inicio_min != null && p.inicio_min <= 30) {
      chaveEvento = `chegando:${p.nome}:${Math.round((agora + p.inicio_min * 60000) / 1800000)}`;
      textoAviso = `Chuva chegando em ${p.nome} em ~${p.inicio_min} min.`;
    }
    if (!chaveEvento || localStorage.getItem('ulmo.aviso.' + chaveEvento)) return;
    localStorage.setItem('ulmo.aviso.' + chaveEvento, '1');
    const opcoes = { body: textoAviso, icon: '/icones/icone-192.png', badge: '/icones/icone-192.png' };
    try {
      const reg = await navigator.serviceWorker.ready;
      await reg.showNotification('Ulmo · chuva', opcoes);
    } catch (e) {
      new Notification('Ulmo · chuva', opcoes);
    }
  }

  function agendaAviso() {
    if (timerAviso) clearInterval(timerAviso);
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    timerAviso = setInterval(verificaAviso, 60000);
    verificaAviso();
  }

  $('ativar-avisos').addEventListener('click', async () => {
    const permissao = await Notification.requestPermission();
    mostraBotaoAviso();
    if (permissao === 'granted') {
      $('aviso-permissao').textContent = 'Avisos ligados enquanto o app estiver aberto. Para avisos com ele fechado, use o monitor no Termux.';
      agendaAviso();
    }
  });

  /* ------------------------------------------------------------ PWA e versão */
  async function registraServiceWorker() {
    if (!('serviceWorker' in navigator)) return;
    try {
      registro = await navigator.serviceWorker.register('/sw.js');
    } catch (e) { return; }
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (recarregarAoAtivar) location.reload();
    });
  }

  async function confereVersao() {
    try {
      const { versao } = await (await fetch('/api/versao')).json();
      if (!versaoCarregada) versaoCarregada = versao;
      else if (versao !== versaoCarregada) {
        $('banner-versao').hidden = false;
        if (registro) registro.update();
      }
    } catch (e) { /* sem servidor: segue com o que está em cache */ }
  }

  $('aplicar-versao').addEventListener('click', () => {
    recarregarAoAtivar = true;
    if (registro && registro.waiting) registro.waiting.postMessage({ tipo: 'PULAR' });
    else location.reload();
  });

  let instalacao = null;
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    instalacao = e;
    $('btnInstalar').hidden = false;
  });
  $('btnInstalar').addEventListener('click', async () => {
    if (!instalacao) return;
    instalacao.prompt();
    await instalacao.userChoice;
    instalacao = null;
    $('btnInstalar').hidden = true;
  });

  /* ------------------------------------------------------------ estado */
  function aplica(dados) {
    estado = dados;
    $('atualizado').textContent = dados.erro
      ? `última tentativa: ${dados.atualizado} · ${dados.erro}`
      : `atualizado ${dados.atualizado}`;
    const nova = `${(dados.quadros.at(-1) || {}).url}|${(dados.previsao.at(-1) || {}).url}`;
    if (chave === null || nova !== chave) {
      const primeira = chave === null;
      chave = nova;
      montaQuadros(dados);
      mostra(primeira ? dados.quadros.length - 1 : Math.min(indice, quadros.length - 1));
    }
    preparaExtras(dados);
    const cal = dados.calibracao;
    $('calibracao').textContent = cal && cal.aplicado
      ? `Intensidade ajustada pelo acumulado de 1 h: ×${fmt(cal.fator, 2)}` : '';
    pintaPonto(dados.ponto);
    pintaPontos(dados.pontos || [], dados.ponto_id);
    carregaHistorico(dados.ponto_id);
    pintaAlertas(dados.alertas, dados.alerta_local);
    mostraBotaoAviso();
  }

  async function recarrega(forcar) {
    const botao = $('btnAtualizar');
    if (forcar) { botao.disabled = true; botao.textContent = '…'; }
    try {
      const r = await fetch(forcar ? '/atualizar' : '/api/estado');
      aplica(await r.json());
    } catch (e) {
      $('atualizado').textContent = 'sem conexão com o servidor local' + (navigator.onLine ? '' : ' (offline)');
    } finally {
      botao.disabled = false;
      botao.textContent = '↻';
    }
  }

  $('btnAtualizar').addEventListener('click', () => recarrega(true));

  /* ------------------------------------------------------------ painel móvel */
  $('alca').addEventListener('click', () => document.querySelector('aside').classList.toggle('aberto'));

  /* ------------------------------------------------------------ início */
  registraServiceWorker();
  confereVersao();
  agendaAviso();
  recarrega(false);
  setInterval(() => { if (!tocando) recarrega(false); }, 60000);
  setInterval(confereVersao, 60000);
})();
