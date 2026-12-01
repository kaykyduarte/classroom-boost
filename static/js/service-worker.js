
// Receber notificações push
self.addEventListener("push", (event) => {
    let dados = {
        titulo: "Classroom Boost",
        mensagem: "Você possui uma nova notificação.",
    };

    if (event.data) {
        try {
            dados = {
                ...dados,
                ...event.data.json(),
            };
        } catch {
            // Mantém a mensagem padrão se o JSON for inválido.
        }
    }

    const opcoes = {
        body: dados.mensagem,
        data: {
            url: "/notificacoes/",
        },
    };

    event.waitUntil(
        self.registration.showNotification(
            dados.titulo,
            opcoes
        )
    );
});


// Abrir o sistema ao clicar na notificação
self.addEventListener("notificationclick", (event) => {
    event.notification.close();

    const url = new URL(
        "/notificacoes/",
        self.location.origin
    ).href;

    event.waitUntil(
        self.clients.openWindow(url)
    );
});
