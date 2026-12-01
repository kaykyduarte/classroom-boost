
const ativarPush = document.getElementById("ativar-push");
const desativarPush = document.getElementById("desativar-push");
const statusPush = document.getElementById("status-push");

function navegadorCompativel() {
    return (
        window.isSecureContext &&
        "serviceWorker" in navigator &&
        "PushManager" in window &&
        "Notification" in window
    );
}


function converterChaveVapid(chave) {
    const padding = "=".repeat(
        (4 - chave.length % 4) % 4
    );

    const base64 = (chave + padding)
        .replace(/-/g, "+")
        .replace(/_/g, "/");

    const dados = window.atob(base64);

    return Uint8Array.from(
        dados,
        caractere => caractere.charCodeAt(0)
    );
}


function obterCsrfToken() {
    return document.querySelector(
        "[name=csrfmiddlewaretoken]"
    ).value;
}


async function enviarJson(url, dados) {
    const response = await fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": obterCsrfToken(),
        },
        body: JSON.stringify(dados),
    });

    if (!response.ok || response.redirected) {
        const erro = new Error(
            `Falha na requisição: ${response.status}`
        );

        erro.status = response.status;

        throw erro;
    }

    const resultado = await response.json();

    if (!resultado.success) {
        throw new Error("Operação não concluída.");
    }

    return resultado;
}


async function registrarServiceWorker() {
    await navigator.serviceWorker.register(
        "/service-worker.js"
    );

    return navigator.serviceWorker.ready;
}


async function ativarNotificacoes() {
    if (!navegadorCompativel()) {
        statusPush.textContent =
            "Navegador incompatível com Web Push.";
        return;
    }

    const permissao = await Notification.requestPermission();

    if (permissao !== "granted") {
        statusPush.textContent =
            "Permissão não concedida.";
        return;
    }

    const registro = await registrarServiceWorker();

    const response = await fetch(
        "/notificacoes/push/chave-publica/"
    );

    if (!response.ok || response.redirected) {
        throw new Error("Chave VAPID indisponível.");
    }

    const dados = await response.json();

    let inscricao = await registro.pushManager.getSubscription();

    if (!inscricao) {
        inscricao = await registro.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: converterChaveVapid(
                dados.public_key
            ),
        });
    }

    try {
        await enviarJson(
            "/notificacoes/push/inscrever/",
            inscricao.toJSON()
        );
    } catch (erro) {
        if (erro.status !== 409) {
            throw erro;
        }

        const cancelada = await inscricao.unsubscribe();

        if (!cancelada) {
            throw new Error(
                "Não foi possível remover a inscrição anterior."
            );
        }

        inscricao = await registro.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: converterChaveVapid(
                dados.public_key
            ),
        });

        await enviarJson(
            "/notificacoes/push/inscrever/",
            inscricao.toJSON()
        );
    }

    statusPush.textContent = "Notificações ativadas!";
}


async function desativarNotificacoes() {
    if (!navegadorCompativel()) {
        return;
    }

    const registro = await registrarServiceWorker();

    const inscricao =
        await registro.pushManager.getSubscription();

    if (!inscricao) {
        statusPush.textContent =
            "Nenhuma inscrição neste navegador.";
        return;
    }

    await enviarJson(
        "/notificacoes/push/cancelar/",
        { endpoint: inscricao.endpoint }
    );

    const cancelada = await inscricao.unsubscribe();

    statusPush.textContent = cancelada
        ? "Notificações desativadas."
        : "Envio desativado no servidor.";
}


async function executarOperacao(operacao) {
    ativarPush.disabled = true;
    desativarPush.disabled = true;

    try {
        await operacao();
    } catch (erro) {
        console.error(erro.message);

        statusPush.textContent =
            "Não foi possível concluir a operação.";
    } finally {
        ativarPush.disabled = false;
        desativarPush.disabled = false;
    }
}


if (ativarPush && desativarPush && statusPush) {
    if (navegadorCompativel()) {
        ativarPush.addEventListener("click", () => {
            executarOperacao(ativarNotificacoes);
        });

        desativarPush.addEventListener("click", () => {
            executarOperacao(desativarNotificacoes);
        });
    } else {
        ativarPush.disabled = true;
        desativarPush.disabled = true;

        statusPush.textContent =
            "Web Push indisponível neste navegador.";
    }
}
