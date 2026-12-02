# Classroom Boost — início rápido

Este pacote é uma demonstração acadêmica com dados fictícios. Não exige Git. Não transporta `.venv`, banco de desenvolvimento, chaves ou `.env` pessoais.

## 1. Extrair e preparar

Extraia o ZIP inteiro para uma pasta local. Abra o PowerShell na pasta que contém este arquivo e execute:

```powershell
.\preparar_demo.ps1
```

O script prefere Python 3.14, informa a versão/arquitetura e instala dos arquivos em `dependencias`. Se precisar escolher o executável, use `-PythonExe 'C:\caminho\python.exe'`. Com internet e falha dos wheels, use explicitamente `-Online`.

Os wheels são para Windows x64, Python padrão com GIL. Há arquivos para 3.14 e 3.13. A instalação offline, as páginas locais e 332 testes foram validados na cópia extraída com Python 3.13.14. Os wheels 3.14 foram resolvidos, mas a execução nessa versão precisa do ensaio no notebook.

O banco `classroom-boost/db_demo.sqlite3` deve existir. O script não o sobrescreve nem aplica migrations.

## 2. Definir senhas locais e atualizar prazos

Contas principais: `professor_demo`, `aluno_demo`, `aluno_novo`, `aluno_dedicado`. Novas contas do catálogo não têm senha utilizável até o operador defini-la. Se já definiu em casa, os hashes foram preservados no banco.

```powershell
cd .\classroom-boost
.\.venv\Scripts\python.exe manage.py changepassword professor_demo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py changepassword aluno_demo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py changepassword aluno_novo --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py popular_demo --atualizar-prazos --settings=config.settings_demo
cd ..
```

O Django pede a senha sem exibi-la. Não a escreva em arquivos. Popular novamente não redefine senhas nem apaga interações. A atualização de prazos é explícita e restrita ao catálogo fictício.

## 3. Iniciar

```powershell
.\iniciar_demo.ps1
```

Acesse **http://127.0.0.1:8000/**. Em outro terminal, na mesma pasta:

```powershell
.\iniciar_lembretes.ps1
```

O intervalo padrão é 60 segundos e os lembretes usam `--sem-push`. Para uma execução, use `-UmaVez`. Ctrl+C encerra cada processo em seu terminal.

Use Chrome e Edge ou perfis separados para manter aluno e professor conectados simultaneamente.

## 4. Demonstrar

O professor tem indicadores parciais. O `aluno_demo` tem 40 XP: uma nova notificação importante visualizada concede os 10 XP previstos e permite mostrar a evolução de nível. `aluno_novo` começa sem conquistas. Concluir tarefas ou desbloquear medalhas não concede XP.

Publique uma atividade com prazo de até 24 horas, veja a notificação interna como aluno, visualize-a, confira nível e ranking, conclua uma tarefa e use o chat privado. Não interprete dados fictícios como evidências de eficácia educacional.

## 5. Internet e push opcionais

As funcionalidades locais continuam sem internet. O pacote usa fontes locais. Push exige conexão, chaves novas e inscrição no navegador do notebook.

Gere chaves apenas se quiser realizar a validação manual:

```powershell
cd .\classroom-boost
.\.venv\Scripts\python.exe -m config.demo_segredos --vapid --contato 'mailto:seu-email-de-contato'
```

Informe um contato válido, reinicie o servidor, entre como aluno e clique em Ativar notificações. Publique uma **nova** atividade para testar o pop-up. O comando não exibe chaves nem substitui arquivos privados existentes. Para push dos lembretes, use explicitamente `iniciar_lembretes.ps1 -ComPush`.

Avisos já criados com `--sem-push` não são reenviados. Se a rede bloquear, continue com notificações internas.

## Problemas e alternativa manual

Não altere políticas do Windows se scripts estiverem bloqueados. Os comandos manuais, solução de problemas, contas completas e roteiro estão em **classroom-boost/docs/DEMONSTRACAO.md**.

Neste computador a política bloqueou `.ps1`; a sintaxe dos scripts foi conferida e os equivalentes manuais foram utilizados com sucesso.

Para iniciar manualmente com a `.venv` já preparada, dentro de `classroom-boost`:

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload --settings=config.settings_demo
```

Se a porta estiver ocupada, use `-Porta 8001` no script ou ajuste o endereço no comando. Não encerre processos desconhecidos.

No encerramento, pare os dois terminais, saia das contas e desative notificações no perfil utilizado. Remova pelo Explorador somente as chaves privadas desta extração, conferindo o caminho. Nenhum segredo de desenvolvimento deve ser transportado separadamente.
