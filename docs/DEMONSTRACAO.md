# Classroom Boost — demonstração acadêmica portátil

Este ambiente contém **dados fictícios**, não evidências de eficácia educacional. O produto continua com suas regras aprovadas. A configuração padrão de desenvolvimento foi preservada.

## Ambientes e segurança

| Ambiente | Configuração | Banco |
|---|---|---|
| Desenvolvimento | `config.settings` | `db.sqlite3` |
| Demonstração | `config.settings_demo` | `db_demo.sqlite3` |

Selecione a demonstração explicitamente em **todos** os comandos Django. `popular_demo` recusa a configuração padrão e qualquer outro banco em disco. O pacote exportado também recusa comandos `manage.py` sem configuração de demonstração explícita.

O servidor fica em `127.0.0.1`, não na rede da faculdade. DEBUG permanece habilitado exclusivamente para esta apresentação local e seus arquivos estáticos. Não use estes scripts como infraestrutura de produção.

Senhas, chaves e banco de desenvolvimento não entram no ZIP. O exportador remove a chave de sessão literal da **cópia** de `config/settings.py`; o arquivo original não é alterado. A configuração demo usa segredo e VAPID próprios. `requirements.txt` e migrations não foram modificados.

## Preparação em casa

Use o Python 3.13.14 e a `.venv` existentes. Não copie essa `.venv` para o notebook.

Na raiz do repositório, após autorização para criar/aplicar migrations **somente no banco demo**:

```powershell
.\.venv\Scripts\python.exe -m config.demo_segredos
.\.venv\Scripts\python.exe manage.py migrate --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py popular_demo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py check --settings=config.settings_demo
```

O comando não aplica migrations, não exclui registros, não redefine senhas e não agenda push. Executá-lo novamente preserva as datas, o histórico e as interações já realizadas. Nomes reservados em conflito fazem a transação ser revertida.

### Contas e senhas

Todas as pessoas são fictícias. Contas novas são criadas sem senha utilizável. Defina localmente apenas as contas que pretende apresentar:

```powershell
.\.venv\Scripts\python.exe manage.py changepassword professor_demo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py changepassword aluno_demo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py changepassword aluno_novo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py changepassword aluno_dedicado --settings=config.settings_demo
```

O Django pede a senha interativamente sem mostrá-la. Não a inclua no comando, em arquivos ou no chat. O banco transporta apenas os hashes das senhas fictícias. É possível usar `changepassword` novamente no notebook; popular novamente não redefine senhas.

| Conta | Cenário inicial |
|---|---|
| `professor_demo` | Estrutura de Dados e Programação em Python; indicadores parciais |
| `professor_secundario` | Estatística Aplicada; isolamento das turmas |
| `professor_banco` | Banco de Dados |
| `aluno_demo` | 40 XP, faltam 10 XP para Aprendiz; conclusões e medalhas parciais |
| `aluno_novo` | Sem XP, sem conclusões e sem medalhas |
| `aluno_dedicado` | 150 XP, nível Dedicado, cinco conclusões |
| `aluno_atento` | 70 XP |
| `aluno_python`, `aluno_dados`, `aluno_estatistica` | Participação variada |
| `aluno_banco`, `aluno_pesquisa`, `aluno_iniciante` | Participação variada |
| `aluno_modelagem`, `aluno_consulta` | Participação variada |

O conjunto inicial tem 3 professores, 12 alunos, 4 disciplinas, 25 matrículas, 20 atividades, 126 notificações, 18 conclusões, 6 conversas e 18 mensagens. Há 44 eventos legítimos de 10 XP, totalizando 440 XP distribuídos. Não se criam níveis elevados artificialmente: Mestre continua disponível no produto, mas não é forçado no conjunto fictício.

### Atualizar os prazos antes de apresentar

O catálogo tem prazos relativos de 72, 36, 18, -12 e 42 horas, por disciplina. Se preparar em casa e usar depois, execute explicitamente:

```powershell
.\.venv\Scripts\python.exe manage.py popular_demo --atualizar-prazos --settings=config.settings_demo
```

Isso reposiciona apenas os prazos das 20 atividades identificadas pelo catálogo e pelo marcador de demonstração. Não altera atividades manuais, XP, conclusões, senhas nem notificações existentes. Os avisos antigos mantêm sua prioridade histórica. O comando informa quantos prazos atualizou.

Os lembretes existentes não são apagados nem reenviados. Para uma nova demonstração de push depois de executar `--sem-push`, publique uma nova atividade. Atualizar prazos não reinicia os lembretes nem as conquistas.

### Executar e conferir em casa

```powershell
.\demo\iniciar_demo.ps1
```

Em outro terminal:

```powershell
.\demo\iniciar_lembretes.ps1 -Intervalo 60
```

O segundo script usa `--sem-push` por padrão, aceita `-UmaVez` e pode ser encerrado com Ctrl+C. Falhas respeitam o intervalo, sem repetir aceleradamente. Os scripts não mudam políticas do Windows nem aplicam migrations.

Use Chrome para professor e Edge para aluno, ou dois perfis separados. Duas abas de uma mesma sessão compartilham login; perfis são necessários para sessões independentes.

## Dependências offline e Python

O ambiente de desenvolvimento utiliza Python **3.13.14**. Python 3.14 não estava instalado neste computador. Não foi instalado outro Python nem alterada a `.venv` de desenvolvimento.

Os metadados das versões fixadas permitem Python 3.14. Foram obtidos wheels universais, ABI3 e específicos de CPython 3.14 **Windows x64, com GIL padrão**. As dependências compiladas incluem aiohttp, cffi, charset-normalizer, frozenlist, multidict, propcache e yarl. Cryptography utiliza wheel ABI3. `http_ece` tem wheel universal preparado a partir do cache local.

O pacote também pode incluir os sete wheels CPython 3.13 correspondentes para testar a transferência no Python disponível. São as mesmas 24 dependências e versões, não bibliotecas adicionais. Pip seleciona automaticamente o wheel adequado.

A resolução offline para 3.14 não equivale à execução dos testes nessa versão. Confirme a versão, arquitetura e funcionamento no notebook. ARM64, Windows 32 bits e Python livre de GIL requerem outro conjunto de wheels.

Para refazer o download em casa, fora do repositório:

```powershell
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.14 --implementation cp --abi cp314 --abi abi3 --abi none --dest ..\dependencias-demo314 -r requirements.txt
```

Se `http_ece` não tiver wheel no índice, prepare seu wheel universal sem alterar o ambiente atual e repita o download com `--find-links`:

```powershell
.\.venv\Scripts\python.exe -m pip wheel --no-deps --wheel-dir ..\dependencias-demo314 http_ece==1.2.1
.\.venv\Scripts\python.exe -m pip download --find-links ..\dependencias-demo314 --only-binary=:all: --platform win_amd64 --python-version 3.14 --implementation cp --abi cp314 --abi abi3 --abi none --dest ..\dependencias-demo314 -r requirements.txt
```

Não troque versões apenas por falha de download. Verifique rede, versão e arquitetura primeiro. Fontes: [Django no PyPI](https://pypi.org/project/Django/6.1.2/), [cryptography](https://pypi.org/project/cryptography/50.0.2/), [pywebpush](https://pypi.org/project/pywebpush/2.5.0/).

## Exportar o ZIP

Encerre com Ctrl+C **o servidor e o loop de lembretes**. Não copie manualmente o SQLite enquanto houver escrita.

Escolha um diretório novo fora do repositório:

```powershell
.\.venv\Scripts\python.exe demo\gerar_pacote.py --destino ..\Entrega-Classroom-Demo --dependencias ..\dependencias-demo314
```

Pode repetir `--dependencias` para incluir os wheels 3.13. O exportador recusa sobrescrever uma entrega existente. Ele cria uma pasta e `Classroom-Boost-Apresentacao.zip`, verifica o ZIP e inclui um manifesto SHA-256.

O backup SQLite impede escritores concorrentes e usa a API de backup. A cópia exportada é normalizada sem WAL e verificada. Somente nessa cópia são removidas sessões de login e inscrições push; nenhum registro do banco de origem é excluído.

O ZIP não contém `.git`, `.venv`, `.venv314`, caches, `.env`, `.demo_privado`, chaves VAPID, banco de desenvolvimento ou backups. A importação das fontes Google é retirada somente do CSS exportado: Arial e fontes locais são o fallback, sem CDN no pacote. A interface principal do repositório é preservada.

Copie o ZIP para o pendrive. Não transporte segredos de desenvolvimento. Gere a configuração privada demo no próprio notebook. Se usar o diretório de entrega já preparado, não copie sua `.venv` de simulação; transporte apenas o ZIP.

## No notebook da faculdade

Extraia o ZIP inteiro para uma pasta local. Evite executar diretamente dentro do ZIP. Abra o PowerShell nessa pasta, onde estão os scripts.

```powershell
python --version
python -c "import struct,platform; print(platform.machine(), struct.calcsize('P')*8)"
.\preparar_demo.ps1
.\iniciar_demo.ps1
```

`preparar_demo.ps1` prefere `py -3.14`, informa a versão e arquitetura, cria a `.venv` local ou verifica a existente e instala exclusivamente dos wheels locais. Não baixa programas, não remove ambientes nem aplica migrations. Para escolher o interpretador:

```powershell
.\preparar_demo.ps1 -PythonExe 'C:\caminho com espacos\python.exe'
```

Se os wheels forem insuficientes e houver internet:

```powershell
.\preparar_demo.ps1 -Online
```

O pacote já deve conter `classroom-boost\db_demo.sqlite3`. Se estiver ausente, interrompa e recupere a entrega correta. O script não cria um banco vazio silenciosamente.

Se migrations estiverem pendentes, o script para e informa o problema. Revise antes de autorizar `migrate --settings=config.settings_demo`; não use `migrate` sem configuração explícita.

Se não definiu as senhas em casa, abra outro terminal:

```powershell
cd .\classroom-boost
.\.venv\Scripts\python.exe manage.py changepassword professor_demo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py changepassword aluno_demo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py changepassword aluno_novo --settings=config.settings_demo
```

Acesse **http://127.0.0.1:8000/**. O aviso discreto de dados fictícios deve aparecer. Atualize os prazos explicitamente antes de iniciar o loop de lembretes.

Em outro terminal, na pasta dos scripts:

```powershell
.\iniciar_lembretes.ps1
```

### Se o PowerShell bloquear scripts

Não altere a política de execução. Use os comandos manuais no PowerShell, dentro de `classroom-boost`:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --find-links=..\dependencias -r requirements.txt
.\.venv\Scripts\python.exe -m config.demo_segredos
.\.venv\Scripts\python.exe manage.py check --settings=config.settings_demo
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe manage.py migrate --check --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py popular_demo --atualizar-prazos --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload --settings=config.settings_demo
```

Não recrie uma `.venv` existente incompatível: extraia novamente em outra pasta ou selecione o interpretador correto. Para instalação online, remova `--no-index --find-links=..\dependencias` do comando pip.

Em outro terminal, dentro de `classroom-boost`, o loop manual equivalente é:

```powershell
while ($true) {
    .\.venv\Scripts\python.exe manage.py gerar_lembretes --sem-push --settings=config.settings_demo
    Start-Sleep -Seconds 60
}
```

Ctrl+C encerra o servidor ou o loop no respectivo terminal. Nenhum agendador permanente é instalado.

## Web Push opcional, com internet

A apresentação funciona sem push. Para validar push real manualmente, apenas quando o operador decidir:

1. No notebook, dentro de `classroom-boost`, gere chaves exclusivas:

   ```powershell
   .\.venv\Scripts\python.exe -m config.demo_segredos --vapid --contato 'mailto:seu-email-de-contato'
   ```

2. Informe um contato real válido do operador. O comando cria `.demo_privado/vapid_private.pem` e `.demo_privado/demo.env`, sem exibir as chaves. Recusa sobrescrever arquivos existentes.
3. Reinicie servidor e loop para carregar a configuração. Não copie `.env` ou chaves de desenvolvimento.
4. Entre como aluno no navegador do notebook e clique **Ativar notificações**. Permita notificações no navegador e no Windows.
5. No navegador do professor, publique uma **nova** atividade com prazo menor que 24 horas. Isso pode enviar push real para a nova inscrição; ao clicar, a notificação deve abrir a lista interna.
6. Para permitir push também nos lembretes, use explicitamente `iniciar_lembretes.ps1 -ComPush`. O padrão continua sem push.

Nunca transporte inscrições do computador pessoal. O banco exportado contém zero inscrições e zero sessões. Não execute envios reais na população ou em testes automatizados. O modo `--sem-push` cria avisos definitivos; removê-lo depois não reenvia os mesmos lembretes.

Se a rede bloquear push, continue com notificações internas. Não desative validadores de endpoint, TLS, CSRF, autenticação ou autorização para contornar a rede.

## Sem internet

Login, disciplinas, matrículas, atividades, notificações internas, chat local, conclusão, lembretes internos, dashboards, XP, ranking, níveis e medalhas usam o servidor local e SQLite. Os arquivos estáticos exportados não dependem de CDN.

Não clique em Ativar notificações para demonstrar a parte offline. Mantenha o loop padrão sem push. Uma falha de rede não impede as outras funcionalidades.

## Roteiro recomendado para a banca

1. Professor: dashboard e indicadores parciais, disciplinas e alunos.
2. Publicar uma nova atividade com prazo inferior a 24 horas.
3. Aluno principal: consultar aviso, visualizar e ganhar os 10 XP previstos; partir de 40 XP permite mostrar a chegada a Aprendiz.
4. Mostrar evolução de XP, ranking e medalhas calculadas.
5. Executar lembretes internos e conferir avisos para tarefas pendentes.
6. Concluir uma atividade e conferir o progresso acadêmico, sem XP adicional.
7. Opcionalmente usar `aluno_novo` para mostrar o primeiro desbloqueio de notificação e conclusão.
8. Enviar uma mensagem na conversa existente com o professor.
9. Professor: conferir os indicadores atualizados.

Com internet, acrescente o recebimento e a abertura do push. Sem internet, faça a mesma sequência usando a lista interna. Não apresente métricas fictícias como comprovação de impacto real.

## Solução de problemas

| Problema | Procedimento |
|---|---|
| Python não reconhecido | Teste `py -3.14 --version`; informe `-PythonExe` ou use o caminho completo. Instalação de Python é manual. |
| Scripts bloqueados | Use os comandos manuais acima, sem modificar políticas do Windows. |
| Dependência incompatível | Confira versão, arquitetura x64 e GIL padrão; não misture wheels de outra plataforma nem altere versões indiscriminadamente. |
| Falha offline | Confirme a pasta `dependencias` e os wheels completos. Com internet, use `-Online`. Não dependa de compilar bibliotecas no notebook. |
| Porta 8000 ocupada | Não encerre processos desconhecidos. Use `iniciar_demo.ps1 -Porta 8001` e acesse a nova porta, ou encerre seu servidor anterior com Ctrl+C. |
| Banco ausente | Recupere o ZIP completo preparado em casa; não copie `db.sqlite3` para o lugar do banco demo. |
| VAPID ausente | Continue sem push. Configure chaves próprias com `config.demo_segredos --vapid` e reinicie. |
| Push bloqueado | Confira permissões e Não perturbe. Se a rede bloquear, use notificações internas. |
| Internet indisponível | Instale offline e use o servidor local. As fontes do pacote são locais. |
| Prazos vencidos | Execute explicitamente `popular_demo --atualizar-prazos --settings=config.settings_demo`. Isso não apaga lembretes já existentes. |
| Nome reservado em conflito | Não exclua registros. Use uma cópia nova do banco demo original e preserve a anterior para revisão. |

## Validação e encerramento

Resultados desta preparação, em Python **3.13.14 / Windows x64**:

- 332 testes aprovados no repositório: 307 anteriores e 25 específicos de demonstração; zero falhas, erros, ignorados ou tentativas HTTP externas.
- Os mesmos 332 testes aprovados no ZIP extraído em outra pasta, com uma `.venv` nova e `config.settings_demo`.
- Instalação real offline das 24 dependências a partir do próprio pacote; 31 wheels cobrem 3.13 e 3.14, com universais/ABI3 compartilhados.
- Resolução offline de todas as dependências para 3.14 aprovada, sem execução de Python 3.14 neste computador.
- Servidor real da cópia extraída: 20 acessos a páginas autenticadas, dois bloqueios de autorização e quatro recursos estáticos conferidos com comunicação HTTP externa bloqueada.
- Primeira geração no banco da simulação criou 66 lembretes internos; segunda execução não duplicou os avisos. A cópia original preparada para transporte continua reservada para demonstração.
- A porta 8000 já estava ocupada no desenvolvimento; o ensaio utilizou outra porta de loopback, sem encerrar o servidor existente.
- A política local do Windows bloqueou arquivos `.ps1`. Sua sintaxe foi verificada; a instalação e o ensaio usaram os equivalentes manuais, sem alterar políticas. Valide a execução dos scripts no notebook ou use os comandos manuais documentados.

As verificações de desenvolvimento são `check`, `makemigrations --check --dry-run`, `pip check`, `git diff --check` e a suíte completa. Os testes adicionais usam bancos de teste isolados e mocks/bloqueio de HTTP. Não execute a suíte contra o arquivo de desenvolvimento para simular dados.

No pacote, para conferir os testes sem Git:

```powershell
.\.venv\Scripts\python.exe manage.py test --settings=config.settings_demo
```

A validação em outra pasta com Python 3.13.14 não é validação efetiva no notebook nem prova de execução no 3.14. Faça um ensaio no equipamento de destino antes da banca.

Antes de sair de casa: conferir ZIP, integridade, banco, senhas fictícias, pendrive, espaço e Python x64 no notebook. Antes da banca: extrair, preparar `.venv`, atualizar prazos, conferir logins e iniciar os dois terminais.

Depois da apresentação, encerre servidor e lembretes com Ctrl+C, feche as sessões e desative notificações no navegador utilizado. Se gerou chaves, remova manualmente os arquivos privados da pasta `.demo_privado` desta extração, conferindo o caminho pelo Explorador. Se quiser descartar tudo, selecione no Explorador somente a pasta extraída da apresentação depois de confirmar que está fora do repositório. Não use exclusões recursivas genéricas nem remova a instalação do Python.
