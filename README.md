# MedExpand

**Expanda seu consultório com segurança: do solo ao primeiro sócio.**

## Como rodar

```bash
pip install -r requirements.txt
export SECRET_KEY="sua-chave-secreta"
export DATABASE_URL="medexpand.db"
python app.py
```

No Windows:
```cmd
set SECRET_KEY=sua-chave-secreta
set DATABASE_URL=medexpand.db
python app.py
```

Acesse `http://localhost:5000`.

## Features implementadas

- **Auth** — Cadastro e login com email+senha (hash via werkzeug)
- **Calculadora de Break-even** — Insira salário, custos fixos e ticket médio; veja quantos atendimentos/mês o novo médico precisa fazer para se pagar
- **Grade Semanal** — Monte horários para 2+ médicos seg-sex com tipos (consultório, cirurgia, folga)
- **Checklist de Expansão** — 14 itens pré-definidos (jurídico, RH, agenda, financeiro) com progresso salvo
- **Dashboard de Receita** — Meta vs realizado, atendimentos por médico, projeção de ROI do associado

## Stack

- Python 3 + Flask
- SQLite (criação automática das tabelas no startup)
- htmx (interações sem reload)
- Tailwind CSS via CDN

## Próximos passos

- [ ] Relatórios PDF exportáveis
- [ ] Notificações por email (lembrete de checklist)
- [ ] Comparativo mensal com gráficos (Chart.js)
- [ ] Multi-tenancy com convite de sócio
- [ ] Deploy em produção (Gunicorn + PostgreSQL)
- [ ] Testes automatizados (pytest)
