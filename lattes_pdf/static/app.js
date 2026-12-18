"use strict";

const $ = (id) => document.getElementById(id);

const labels = {
    ready: "Aguardando início",
    running: "Processando",
    completed: "Concluído",
    paused: "Verificação necessária",
    failed: "Falha",
    pending: "Pendente",
    success: "Exportado",
    requires_review: "Verificação necessária"
};


const issueLabels = {
    "Unsupported URL scheme.": "Protocolo do link invalido.",
    "Invalid Lattes domain.": "Dominio Lattes invalido.",
    "Invalid Lattes identifier.": "Identificador Lattes invalido.",
    "Lattes URL cannot be empty.": "Link Lattes nao informado.",
    "Missing professor name.": "Nome do professor nao informado.",
    "Duplicate Lattes identifier.": "Identificador Lattes duplicado."
};

let job = null;
let busy = false;
let pollTimer = null;

async function requestJson(url, options = {}) {
    const response = await fetch(url, options);
    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            typeof data.detail === "string"
                ? data.detail
                : "Não foi possível concluir a solicitação."
        );
    }

    return data;
}

function feedback(message, error = false) {
    $("feedback").textContent = message;
    $("feedback").classList.toggle("error", error);
}

function updateControls() {
    const running = job?.status === "running";
    const ready = job?.status === "ready";

    $("uploadButton").disabled = busy || running;
    $("spreadsheet").disabled = busy || running;

    $("startButton").hidden = !ready;
    $("confirmationLabel").hidden = !ready;

    $("startButton").disabled =
        busy || !ready || !$("confirmation").checked;
}

function renderTable() {
    if (!job) return;

    const query = $("search").value.toLocaleLowerCase("pt-BR");
    const filter = $("statusFilter").value;

    const entries = job.curriculos.filter((entry) => {
        const matchesSearch =
            entry.nome.toLocaleLowerCase("pt-BR").includes(query) ||
            entry.lattes_id.includes(query);

        const matchesStatus =
            filter === "all" || entry.status === filter;

        return matchesSearch && matchesStatus;
    });

    const rows = document.createDocumentFragment();

    for (const entry of entries) {
        const row = document.createElement("tr");

        for (const value of [entry.nome, entry.lattes_id]) {
            const cell = document.createElement("td");
            cell.textContent = value;
            row.appendChild(cell);
        }

        const statusCell = document.createElement("td");
        const badge = document.createElement("span");

        badge.className = "status";
        badge.dataset.state = entry.status;
        badge.textContent = labels[entry.status] || entry.status;

        statusCell.appendChild(badge);
        row.appendChild(statusCell);

        const linkCell = document.createElement("td");
        const link = document.createElement("a");

        link.href = entry.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Abrir currículo";

        linkCell.appendChild(link);
        row.appendChild(linkCell);
        rows.appendChild(row);
    }

    $("tableRows").replaceChildren(rows);
    $("rowsCount").textContent =
        `${entries.length} de ${job.validos} currículos`;
}

function renderJob(data) {
    job = data;

    $("jobPanel").hidden = false;
    $("validCount").textContent = job.validos;
    $("invalidCount").textContent = job.invalidos;
    $("exportedCount").textContent = job.exportados;
    $("pendingCount").textContent = job.pendentes;

    $("jobStatus").textContent = labels[job.status] || job.status;
    $("jobStatus").dataset.state = job.status;

    $("progress").max = job.validos || 1;
    $("progress").value = job.processados;

    $("progress").setAttribute(
        "aria-label",
        "Progresso da exportação"
    );

    const messages = {
        ready: "Confira os registros e confirme o início da exportação.",
        running: `${job.processados} de ${job.validos} registros processados.`,
        completed: `${job.exportados} currículos exportados. ${job.falhas} falhas.`,
        paused: "Processamento pausado. Verifique o currículo indicado na tabela. O ZIP parcial está disponível.",
        failed: job.erro || "O processamento não pôde ser concluído."
    };

    $("jobMessage").textContent = messages[job.status] || "";

    $("downloadButton").hidden = !job.download_disponivel;

    if (job.download_disponivel) {
        $("downloadButton").href =
            `/api/jobs/${encodeURIComponent(job.id)}/download`;

        $("downloadButton").textContent =
            job.status === "paused"
                ? "Baixar ZIP parcial"
                : "Baixar ZIP";
    }

    $("problemPanel").hidden = job.problemas.length === 0;

    const issues = document.createDocumentFragment();

    for (const issue of job.problemas) {
        const item = document.createElement("li");
        item.textContent = `Linha ${issue.linha}: ${issueLabels[issue.motivo] || issue.motivo}`;
        issues.appendChild(item);
    }

    $("problemList").replaceChildren(issues);

    renderTable();
    updateControls();
}

async function pollStatus(jobId) {
    if (!job || job.id !== jobId) return;

    try {
        const data = await requestJson(
            `/api/jobs/${encodeURIComponent(jobId)}`
        );

        if (job.id !== jobId) return;

        renderJob(data);
        feedback("");

    } catch (error) {
        feedback(error.message, true);
    }

    if (job?.id === jobId && job.status === "running") {
        pollTimer = setTimeout(
            () => pollStatus(jobId),
            1500
        );
    }
}

$("spreadsheet").addEventListener("change", () => {
    const file = $("spreadsheet").files[0];

    $("fileName").textContent =
        file ? file.name : "Formato XLSX · Até 10 MB";
});

$("uploadForm").addEventListener("submit", async (event) => {
    event.preventDefault();

    const file = $("spreadsheet").files[0];

    if (!file || busy || job?.status === "running") return;

    if (!file.name.toLowerCase().endsWith(".xlsx")) {
        feedback("Selecione um arquivo XLSX.", true);
        return;
    }

    if (file.size > 10 * 1024 * 1024) {
        feedback("O arquivo excede o limite de 10 MB.", true);
        return;
    }

    busy = true;
    updateControls();
    feedback("Validando planilha...");

    try {
        const form = new FormData();
        form.append("file", file);

        const data = await requestJson("/api/jobs", {
            method: "POST",
            body: form
        });

        clearTimeout(pollTimer);

        $("confirmation").checked = false;
        $("search").value = "";
        $("statusFilter").value = "all";

        renderJob(data);
        feedback("Planilha validada com sucesso.");

    } catch (error) {
        feedback(error.message, true);

    } finally {
        busy = false;
        updateControls();
    }
});

$("startButton").addEventListener("click", async () => {
    if (!job || job.status !== "ready" || busy) return;
    if (!$("confirmation").checked) return;

    busy = true;
    updateControls();

    try {
        const data = await requestJson(
            `/api/jobs/${encodeURIComponent(job.id)}/start`,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ confirmado: true })
            }
        );

        renderJob(data);
        feedback("");

        pollStatus(data.id);

    } catch (error) {
        feedback(error.message, true);

    } finally {
        busy = false;
        updateControls();
    }
});

$("confirmation").addEventListener("change", updateControls);
$("search").addEventListener("input", renderTable);
$("statusFilter").addEventListener("change", renderTable);

requestJson("/api/health")
    .then(() => {
        $("connection").textContent = "Servidor local conectado";
    })
    .catch(() => {
        $("connection").textContent = "Servidor indisponível";
    });
