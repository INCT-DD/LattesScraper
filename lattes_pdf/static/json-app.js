"use strict";

(() => {
    const form = document.getElementById("jsonForm");
    const spreadsheet = document.getElementById("jsonSpreadsheet");
    const htmlFiles = document.getElementById("jsonHtmlFiles");
    const count = document.getElementById("jsonFileCount");
    const button = document.getElementById("jsonExportButton");
    const feedback = document.getElementById("jsonFeedback");
    const download = document.getElementById("jsonDownloadButton");

    let processing = false;
    let downloadUrl = null;

    function showFeedback(message, error = false) {
        feedback.textContent = message;
        feedback.classList.toggle("error", error);
    }

    function updateControls() {
        spreadsheet.disabled = processing;
        htmlFiles.disabled = processing;

        button.disabled =
            processing ||
            spreadsheet.files.length !== 1 ||
            htmlFiles.files.length === 0;

        count.textContent =
            `${htmlFiles.files.length} documento(s) selecionado(s)`;

        form.setAttribute("aria-busy", String(processing));
    }

    function clearDownload() {
        if (downloadUrl) {
            URL.revokeObjectURL(downloadUrl);
            downloadUrl = null;
        }

        download.removeAttribute("href");
        download.hidden = true;
    }

    function handleSelection() {
        clearDownload();
        showFeedback("");
        updateControls();
    }

    spreadsheet.addEventListener("change", handleSelection);
    htmlFiles.addEventListener("change", handleSelection);

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        if (button.disabled) {
            return;
        }

        processing = true;
        clearDownload();
        updateControls();

        showFeedback("Processando documentos locais...");

        try {
            const data = new FormData();

            data.append("file", spreadsheet.files[0]);

            for (const file of htmlFiles.files) {
                data.append("html_files", file);
            }

            const response = await fetch("/api/import/json", {
                method: "POST",
                body: data
            });

            if (!response.ok) {
                const error = await response.json().catch(() => ({}));

                throw new Error(
                    typeof error.detail === "string"
                        ? error.detail
                        : "Falha ao processar os documentos."
                );
            }

            const contentType =
                response.headers.get("content-type") || "";

            if (!contentType.includes("application/zip")) {
                throw new Error("Resposta de exportacao invalida.");
            }

            const blob = await response.blob();

            downloadUrl = URL.createObjectURL(blob);

            download.href = downloadUrl;
            download.hidden = false;

            showFeedback(
                "ZIP gerado. Consulte o relatorio para verificar " +
                "os curriculos exportados e pendentes."
            );

        } catch (error) {
            showFeedback(error.message, true);

        } finally {
            processing = false;
            updateControls();
        }
    });

    window.addEventListener("pagehide", clearDownload);

    updateControls();
})();
