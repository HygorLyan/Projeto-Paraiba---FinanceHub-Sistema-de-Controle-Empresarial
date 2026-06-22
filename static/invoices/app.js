const elements = {
  form: document.querySelector("#upload-form"),
  dropzone: document.querySelector("#dropzone"),
  fileInput: document.querySelector("#pdf-input"),
  selectedFile: document.querySelector("#selected-file"),
  selectedFileName: document.querySelector("#selected-file-name"),
  selectedFileSize: document.querySelector("#selected-file-size"),
  extractButton: document.querySelector("#extract-button"),
  resultPanel: document.querySelector("#result-panel"),
  providerBadge: document.querySelector("#provider-badge"),
  formattedView: document.querySelector("#formatted-view"),
  jsonView: document.querySelector("#json-view"),
  jsonOutput: document.querySelector("#json-output"),
  copyButton: document.querySelector("#copy-button"),
  toast: document.querySelector("#toast"),
  tabs: Array.from(document.querySelectorAll(".tab")),
};

const analyzeButton = document.querySelector("#analyze-button");
const analysisSection = document.querySelector("#analysis-section");
const analysisSummary = document.querySelector("#analysis-summary");
const analysisGrid = document.querySelector("#analysis-grid");
const launchSection = document.querySelector("#launch-section");
const launchMessage = document.querySelector("#launch-message");
const launchGrid = document.querySelector("#launch-grid");

const state = {
  currentFile: null,
  latestJson: null,
  provider: "",
  buttonMode: "empty",
  latestExtractionId: null,
  latestExtractionPayload: null,
  latestAnalysisPayload: null,
  latestLaunchPayload: null,
};

const BUTTON_LABELS = {
  empty: "EXTRAIR DADOS",
  ready: "EXTRAIR DADOS",
  loading: "EXTRAINDO...",
};

const ANALYZE_BUTTON_LABELS = {
  ready: "ANALISAR DADOS",
  loading: "ANALISANDO...",
};

initialize();

function initialize() {
  if (!elements.form || !elements.dropzone || !elements.fileInput || !elements.extractButton) {
    return;
  }

  bindEvents();
  renderInitialState();
}

function bindEvents() {
  elements.fileInput.addEventListener("change", handleFileSelection);

  ["dragenter", "dragover"].forEach((eventName) => {
    elements.dropzone.addEventListener(eventName, (event) => {
      event.preventDefault();
      elements.dropzone.classList.add("dragging");
    });
  });

  ["dragleave", "drop"].forEach((eventName) => {
    elements.dropzone.addEventListener(eventName, (event) => {
      event.preventDefault();
      elements.dropzone.classList.remove("dragging");
    });
  });

  elements.dropzone.addEventListener("drop", handleDrop);
  elements.form.addEventListener("submit", handleSubmit);
  elements.copyButton.addEventListener("click", copyJsonToClipboard);
  elements.tabs.forEach((tab) => tab.addEventListener("click", () => showTab(tab.dataset.tab)));

  if (analyzeButton) {
    analyzeButton.addEventListener("click", handleAnalyze);
  }

  if (!elements.extractButton.querySelector("span")) {
    const span = document.createElement("span");
    elements.extractButton.appendChild(span);
  }
}

function renderInitialState() {
  setFile(null);
  setLatestResult(null, "");
  clearAnalysisState(true);
  clearLaunchState(true);
  setAnalyzeButtonState("disabled");
  showTab("formatted");

  state.latestExtractionId = null;
  state.latestExtractionPayload = null;
  state.latestAnalysisPayload = null;
  state.latestLaunchPayload = null;
}

function handleFileSelection() {
  setFile(elements.fileInput.files[0] || null);
}

function handleDrop(event) {
  const droppedFile = Array.from(event.dataTransfer.files).find(isPdfFile);
  if (!droppedFile) {
    showToast("Envie um arquivo PDF.");
    return;
  }

  const transfer = new DataTransfer();
  transfer.items.add(droppedFile);
  elements.fileInput.files = transfer.files;
  setFile(droppedFile);
}

async function handleSubmit(event) {
  event.preventDefault();

  if (!state.currentFile) {
    showToast("Selecione um arquivo PDF.");
    return;
  }

  setButtonMode("loading");

  try {
    const payload = await requestExtraction(state.currentFile);
    if (!payload) {
      return;
    }
    const extractedData = payload?.data || payload;
    const provider = payload?.provider || payload?.source || payload?.fallback || "";
    const extractionId = payload?.id ?? payload?.extraction_id ?? null;

    if (!extractionId) {
      throw new Error("Resposta de extração sem identificador.");
    }

    state.latestExtractionPayload = payload;
    state.latestExtractionId = extractionId;
    clearAnalysisState(true);
    clearLaunchState(true);

    setLatestResult(extractedData, provider);
    renderProvider(provider, payload?.fallback_reason || "");
    renderFormattedResult(extractedData);
    elements.jsonOutput.textContent = JSON.stringify(extractedData, null, 2);
    elements.resultPanel.hidden = false;
    setAnalyzeButtonState("ready");
    showTab("formatted");
    showToast(provider ? `Dados extraídos via ${provider}.` : "Dados extraídos.");
  } catch (error) {
    showToast(error.message || "Falha ao extrair dados.");
  } finally {
    setButtonMode(state.currentFile ? "ready" : "empty");
  }
}

async function requestExtraction(file) {
  const formData = new FormData();
  formData.append("pdf", file);

  const response = await fetch("/api/invoices/extract/", {
    method: "POST",
    headers: {
      "X-CSRFToken": getCsrfToken(),
    },
    body: formData,
  });

  const payload = await response.json();
  if (response.status === 428 && payload.redirect_url) {
    window.location.href = payload.redirect_url;
    return null;
  }
  if (!response.ok) {
    throw new Error(payload.detail || payload.error || "Falha ao extrair dados.");
  }

  return payload;
}

async function handleAnalyze() {
  if (!state.latestExtractionId) {
    showToast("Faça a extração antes de analisar.");
    return;
  }

  if (!analyzeButton) {
    return;
  }

  setAnalyzeButtonState("loading");
  clearAnalysisState();
  clearLaunchState();

  try {
    const response = await fetch(`/api/invoices/analyze/${state.latestExtractionId}/`, {
      method: "POST",
      headers: {
        "X-CSRFToken": getCsrfToken(),
      },
    });

    const payload = await response.json();
    if (response.status === 428 && payload.redirect_url) {
      window.location.href = payload.redirect_url;
      return;
    }
    if (!response.ok) {
      throw new Error(payload.detail || payload.error || "Falha ao analisar dados.");
    }

    state.latestAnalysisPayload = payload;
    updateRawJson(payload);
    renderAnalysis(payload);
    await executeLaunch();
    showToast("Análise concluída e lançamento automático executado.");
  } catch (error) {
    clearLaunchState(true);
    if (analysisSection) {
      analysisSection.hidden = true;
    }
    showToast(error.message || "Falha ao analisar dados.");
  } finally {
    if (state.latestExtractionId) {
      setAnalyzeButtonState("ready");
    } else {
      setAnalyzeButtonState("disabled");
    }
  }
}

async function executeLaunch() {
  const response = await fetch(`/api/invoices/launch/${state.latestExtractionId}/`, {
    method: "POST",
    headers: {
      "X-CSRFToken": getCsrfToken(),
    },
  });

  const payload = await response.json();
  if (response.status === 428 && payload.redirect_url) {
    window.location.href = payload.redirect_url;
    return;
  }
  if (!response.ok) {
    throw new Error(payload.detail || payload.error || "Falha ao executar lançamento.");
  }

  state.latestLaunchPayload = payload;
  updateRawJson(payload);
  renderLaunch(payload);
}

async function copyJsonToClipboard() {
  if (!state.latestJson) {
    return;
  }

  try {
    await navigator.clipboard.writeText(JSON.stringify(state.latestJson, null, 2));
    showToast("JSON copiado.");
  } catch {
    showToast("Não foi possível copiar o JSON.");
  }
}

function setFile(file) {
  state.currentFile = file;

  if (!file) {
    elements.selectedFile.hidden = true;
    elements.selectedFileName.textContent = "";
    elements.selectedFileSize.textContent = "";
    setButtonMode("empty");
    setAnalyzeButtonState("disabled");
    return;
  }

  elements.selectedFile.hidden = false;
  elements.selectedFileName.textContent = file.name;
  elements.selectedFileSize.textContent = formatBytes(file.size);
  setButtonMode("ready");
}

function setLatestResult(data, provider) {
  state.latestJson = data;
  state.provider = provider;
  elements.copyButton.disabled = !data;
}

function setButtonMode(mode) {
  state.buttonMode = mode;
  elements.extractButton.disabled = mode !== "ready";
  elements.extractButton.querySelector("span").textContent = BUTTON_LABELS[mode];
}

function setAnalyzeButtonState(mode) {
  if (!analyzeButton) {
    return;
  }

  switch (mode) {
    case "ready":
      analyzeButton.hidden = false;
      analyzeButton.disabled = false;
      analyzeButton.textContent = ANALYZE_BUTTON_LABELS.ready;
      break;
    case "loading":
      analyzeButton.disabled = true;
      analyzeButton.textContent = ANALYZE_BUTTON_LABELS.loading;
      break;
    case "disabled":
    default:
      analyzeButton.disabled = true;
      analyzeButton.hidden = true;
      break;
  }
}

function clearAnalysisState(resetActions = false) {
  if (analysisSection) {
    analysisSection.hidden = true;
  }
  if (analysisSummary) {
    analysisSummary.hidden = true;
    analysisSummary.textContent = "";
  }
  if (analysisGrid) {
    analysisGrid.innerHTML = "";
  }
  if (resetActions) {
    state.latestAnalysisPayload = null;
  }
}

function clearLaunchState(resetActions = false) {
  if (launchSection) {
    launchSection.hidden = true;
  }
  if (launchMessage) {
    launchMessage.textContent = "";
  }
  if (launchGrid) {
    launchGrid.innerHTML = "";
  }
  if (resetActions) {
    state.latestLaunchPayload = null;
  }
}

function updateRawJson(payload) {
  state.latestJson = payload;
  elements.jsonOutput.textContent = payload ? JSON.stringify(payload, null, 2) : "";
  elements.copyButton.disabled = !state.latestJson;
}

function showTab(name) {
  const isJsonTab = name === "json";

  elements.tabs.forEach((tab) => {
    const selected = tab.dataset.tab === name;
    tab.classList.toggle("active", selected);
    tab.setAttribute("aria-selected", String(selected));
  });

  elements.formattedView.hidden = isJsonTab;
  elements.jsonView.hidden = !isJsonTab;
}

function renderProvider(provider, fallbackReason) {
  if (!provider && !fallbackReason) {
    elements.providerBadge.hidden = true;
    elements.providerBadge.textContent = "";
    return;
  }

  const originLabel = provider ? `Origem: ${provider}` : "Origem: mock";
  elements.providerBadge.textContent = fallbackReason ? `${originLabel} · ${fallbackReason}` : originLabel;
  elements.providerBadge.hidden = false;
}

function renderFormattedResult(data) {
  const supplier = data?.fornecedor || {};
  const billed = data?.faturado || {};
  const products = ensureArray(data?.produtos);
  const installments = ensureArray(data?.parcelas);
  const classifications = ensureArray(data?.classificacoes_despesa);

  elements.formattedView.innerHTML = [
    createDetailCard(
      "Fornecedor",
      "supplier",
      [
        ["Razão Social", supplier.razao_social],
        ["Nome Fantasia", supplier.fantasia],
        ["CNPJ", supplier.cnpj],
        ["Telefone", supplier.telefone],
      ],
    ),
    createDetailCard(
      "Faturado",
      "billed",
      [
        ["Nome Completo", billed.nome_completo || billed.razao_social],
        ["CPF", billed.cpf],
        ["CNPJ", billed.cnpj],
      ],
    ),
    createDetailCard(
      "Nota Fiscal",
      "invoice",
      [
        ["Número da Nota", data.numero_nota_fiscal],
        ["Série", data.serie],
        ["Data de Emissão", data.data_emissao],
        ["Valor Total", formatCurrency(data.valor_total)],
      ],
    ),
    createTableCard(
      "Produtos",
      "products",
      ["Descrição", "Quantidade", "Valor Unitário"],
      products.map((item) => [item.descricao || item.nome || "-", item.quantidade ?? "-", formatCurrency(item.valor_unitario)]),
    ),
    createTableCard(
      "Parcelas",
      "installments",
      ["Número", "Data de Vencimento", "Valor"],
      installments.map((item) => [item.numero ?? "-", item.data_vencimento || item.vencimento || "-", formatCurrency(item.valor)]),
    ),
    createTableCard(
      "Classificações de Despesa",
      "classification",
      ["Categoria", "Justificativa"],
      classifications.map((item) => [item.categoria || "-", item.justificativa || "-"]),
    ),
  ].join("");
}

function createDetailCard(title, className, rows) {
  const content = rows.map(([label, value]) => renderDataRow(label, value)).join("");

  return `
    <article class="data-card ${escapeHtml(className)}">
      <div class="data-card-header">
        <h3>${escapeHtml(title)}</h3>
      </div>
      <div class="data-card-body">
        <dl class="data-grid">${content}</dl>
      </div>
    </article>
  `;
}

function createTableCard(title, className, headers, rows) {
  const headerHtml = headers.map((header) => `<th scope="col">${escapeHtml(header)}</th>`).join("");
  const bodyHtml = rows.length
    ? rows.map((row) => `<tr>${row.map((value) => `<td>${escapeHtml(value)}</td>`).join("")}</tr>`).join("")
    : `<tr><td colspan="${headers.length}">Nenhum dado encontrado.</td></tr>`;

  return `
    <article class="data-card ${escapeHtml(className)}">
      <div class="data-card-header">
        <h3>${escapeHtml(title)}</h3>
      </div>
      <div class="data-card-body">
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>${headerHtml}</tr>
            </thead>
            <tbody>${bodyHtml}</tbody>
          </table>
        </div>
      </div>
    </article>
  `;
}

function renderDataRow(label, value) {
  return `
    <div class="data-row">
      <dt>${escapeHtml(label)}</dt>
      <dd>${escapeHtml(hasValue(value) ? value : "-")}</dd>
    </div>
  `;
}

function ensureArray(value) {
  return Array.isArray(value) ? value : [];
}

function isPdfFile(file) {
  if (!file) {
    return false;
  }

  return file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
}

function getCsrfToken() {
  return document.querySelector("input[name='csrfmiddlewaretoken']").value;
}

function formatBytes(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(2)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatCurrency(value) {
  if (!hasValue(value) || Number.isNaN(Number(value))) {
    return "-";
  }

  return Number(value).toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  });
}

function dueDateLabel(value) {
  return hasValue(value) ? value : "Não tem";
}

function renderAnalysis(payload) {
  const analysis = payload?.analysis || payload || {};
  const blocks = ensureArray(analysis?.blocks);
  const movementType = payload?.movement_type || analysis?.movement_type || "";

  if (!analysis || (typeof analysis === "object" && !Object.keys(analysis).length)) {
    if (analysisSection) {
      analysisSection.hidden = true;
    }
    return;
  }

  const cards = [];
  if (analysis.fornecedor) {
    cards.push(renderAnalysisEntityCard("Fornecedor", analysis.fornecedor));
  }
  if (analysis.faturado) {
    cards.push(renderAnalysisEntityCard("Faturado", analysis.faturado));
  }

  if (blocks.length) {
    blocks.forEach((block) => cards.push(renderMovementAnalysisBlock(block)));
  } else if (Array.isArray(analysis.classificacoes)) {
    cards.push(renderClassificationsAnalysisCard("Classificações consultadas", analysis.classificacoes));
  }

  if (!cards.length) {
    if (analysisSection) {
      analysisSection.hidden = true;
    }
    return;
  }

  if (analysisSummary) {
    analysisSummary.hidden = false;
    analysisSummary.textContent = `Tipo de movimento inferido: ${prettyMovementType(movementType)}`;
  }
  if (analysisGrid) {
    analysisGrid.innerHTML = cards.join("");
  }
  if (analysisSection) {
    analysisSection.hidden = false;
  }
}

function renderAnalysisEntityCard(label, item) {
  const nome = item?.nome || item?.razao_social || "-";
  const documento = item?.documento || item?.cnpj || item?.cpf || "-";
  const exists = resolveExists(item);
  const status = exists ? "EXISTE" : "NÃO CADASTRADO NO BANCO";

  return `
    <article class="analysis-card">
      <h3>${escapeHtml(label)}</h3>
      <p><strong>Extraído do documento:</strong> ${escapeHtml(nome || "-")} | ${escapeHtml(documento || "-")}</p>
      <p><strong>Cadastro no banco:</strong> <span class="analysis-status ${analysisStatusClass(exists)}">${status}</span></p>
    </article>
  `;
}

function renderMovementAnalysisBlock(block) {
  const movementType = block?.movement_type || "";
  const movementLabel = prettyMovementType(movementType);
  const classifications = ensureArray(block?.classificacoes);

  if (!classifications.length) {
    return `
      <article class="analysis-card">
        <h3>${escapeHtml(movementLabel)}</h3>
        <p>Sem classificação cadastrada para este bloco.</p>
      </article>
    `;
  }

  const rows = classifications
    .map((classification, index) => {
      const nome = classification?.descricao || classification?.nome || `Classificação ${index + 1}`;
      const exists = resolveExists(classification);
      const status = exists ? "EXISTE" : "NÃO CADASTRADO NO BANCO";
      return `
        <div class="analysis-item">
          <p><strong>Despesa interpretada:</strong> ${escapeHtml(nome)}</p>
          <p><strong>Cadastro no banco:</strong> <span class="analysis-status ${analysisStatusClass(exists)}">${status}</span></p>
        </div>
      `;
    })
    .join("");

  return `
    <article class="analysis-card">
      <h3>${escapeHtml(movementLabel)}</h3>
      <div class="analysis-items">${rows}</div>
    </article>
  `;
}

function renderClassificationsAnalysisCard(label, classifications) {
  const rows = ensureArray(classifications)
    .map((classification, index) => {
      const descricao = classification?.descricao || classification?.nome || `Classificação ${index + 1}`;
      const exists = resolveExists(classification);
      const status = exists ? "EXISTE" : "NÃO CADASTRADO NO BANCO";

      return `
        <div class="analysis-item">
          <p><strong>Despesa interpretada:</strong> ${escapeHtml(descricao)}</p>
          <p><strong>Cadastro no banco:</strong> <span class="analysis-status ${analysisStatusClass(exists)}">${status}</span></p>
        </div>
      `;
    })
    .join("");

  return `
    <article class="analysis-card">
      <h3>${escapeHtml(label)}</h3>
      <div class="analysis-items">${rows || "<p>Nenhuma classificação encontrada.</p>"}</div>
    </article>
  `;
}

function renderLaunch(payload) {
  const launchData = payload?.launch || payload || {};
  const movements = ensureArray(launchData.movements);
  const movementType = payload?.movement_type || launchData.movement_type || "";
  const launchFornecedor = launchData?.fornecedor || {};
  const launchFaturado = launchData?.faturado || {};
  const launchClassificacoes = ensureArray(launchData?.classificacoes);
  const launchParcelas = ensureArray(launchData?.parcelas);

  if (
    !launchSection ||
    !payload ||
    (!Array.isArray(payload?.launch?.movements) && !launchClassificacoes.length && !launchParcelas.length)
  ) {
    launchSection.hidden = true;
    launchMessage.textContent = "";
    launchGrid.innerHTML = "";
    return;
  }

  const movementSummary = prettyMovementType(movementType);
  const movementCards = movements
    .map((movement, index) => {
      const movementLabel = prettyMovementType(movement?.movement_type || movementType);
      const movementFornecedor = movement?.pessoa || movement?.fornecedor || launchFornecedor;
      const movementFaturado = movement?.faturado || launchFaturado;
      const movementClassificacoes = ensureArray(movement?.classificacoes);
      const movementParcelas = ensureArray(movement?.parcelas);

      const movementClassificationsText = movementClassificacoes.length
        ? movementClassificacoes
            .map((item) => `${escapeHtml(item?.descricao || "Classificação")}`)
            .join("<br>")
        : "-";

      const movementParcelsText = movementParcelas.length
        ? movementParcelas
            .map(
              (item) =>
                `${escapeHtml(item?.identificacao || "-")} | Parcela ${escapeHtml(String(item?.numero || "-"))} |`
                + ` Vencimento ${escapeHtml(dueDateLabel(item?.vencimento || item?.data_vencimento))} |`
                + ` Valor ${escapeHtml(formatCurrency(item?.valor))}`
            )
            .join("<br>")
        : "-";

      return `
        <article class="launch-card">
          <h3>${escapeHtml(`Movimento ${index + 1} (${movementLabel})`)}</h3>
          <p><strong>Fornecedor:</strong> ${escapeHtml(movementFornecedor?.nome || "-")} (${escapeHtml(movementFornecedor?.documento || movementFornecedor?.cnpj || movementFornecedor?.cpf || "-")})</p>
          <p><strong>Faturado:</strong> ${escapeHtml(movementFaturado?.nome || "-")} (${escapeHtml(movementFaturado?.documento || movementFaturado?.cnpj || movementFaturado?.cpf || "-")})</p>
          <p><strong>Classificações:</strong> ${movementClassificationsText}</p>
          <p><strong>Parcelas:</strong> ${movementParcelsText}</p>
        </article>
      `;
    })
    .join("");

  const summaryCards = [
    renderLaunchEntityCard("Fornecedor", launchFornecedor),
    renderLaunchEntityCard("Faturado", launchFaturado),
    launchClassificacoes.length
      ? `<article class="launch-card"><h3>Classificações confirmadas</h3><p>${launchClassificacoes
          .map((item) => `${escapeHtml(item?.descricao || "Sem descrição")}`)
          .join("<br>")}</p></article>`
      : "",
    launchParcelas.length
      ? `<article class="launch-card"><h3>Parcelas confirmadas</h3><p>${launchParcelas
          .map(
            (item) =>
              `${escapeHtml(item?.identificacao || "-")} | Parcela ${escapeHtml(String(item?.numero || "-"))} |`
              + ` Vencimento ${escapeHtml(dueDateLabel(item?.vencimento || item?.data_vencimento))} |`
              + ` Valor ${escapeHtml(formatCurrency(item?.valor))}`
          )
          .join("<br>")}</p></article>`
      : "",
  ]
    .filter(Boolean)
    .join("");

  launchMessage.textContent = `${launchData.message || "Lançamento concluído."} - ${movementSummary}`;
  launchGrid.innerHTML = `${summaryCards}${movementCards}`;
  launchSection.hidden = false;
}

function renderLaunchEntityCard(label, item) {
  if (!item || typeof item !== "object") {
    return "";
  }

  return `
    <article class="launch-card">
      <h3>${escapeHtml(label)}</h3>
      <p><strong>Nome:</strong> ${escapeHtml(item?.nome || "-")}</p>
      <p><strong>Documento:</strong> ${escapeHtml(item?.documento || item?.cnpj || item?.cpf || "-")}</p>
    </article>
  `;
}

function resolveExists(item) {
  if (!item || typeof item !== "object") {
    return false;
  }

  if (typeof item.exists === "boolean") {
    return item.exists;
  }

  const status = String(item.status || "").toUpperCase();
  return status === "EXISTE" || status === "REATIVADO";
}

function analysisStatusClass(exists) {
  return exists ? "status-exists" : "status-missing";
}

function prettyMovementType(movementType) {
  switch (String(movementType || "").toUpperCase()) {
    case "APAGAR":
      return "Contas a Pagar";
    case "ARECEBER":
      return "Contas a Receber";
    case "MISTO":
      return "Contas a Pagar e Contas a Receber";
    default:
      return "Não definido";
  }
}

function hasValue(value) {
  return value !== null && value !== undefined && value !== "";
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.hidden = false;
  clearTimeout(showToast.timeout);
  showToast.timeout = setTimeout(() => {
    elements.toast.hidden = true;
  }, 3600);
}

showTab("formatted");
setButtonMode("empty");
if (analyzeButton) {
  analyzeButton.hidden = true;
  analyzeButton.disabled = true;
}
