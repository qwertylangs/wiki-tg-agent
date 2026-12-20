# Проверка Codex CLI на VPS

## Why

[Первый шаг MVP](../../../../docs/wiki-agent-mvp.md#1-проверить-codex-на-vps) — проверить, сможет ли Codex работать с вики на VPS через подписку ChatGPT и сохранять вход между запусками.

## What Changes

- Подготовить минимальный скилл `$wiki-agent` и синтетическую вики.
- Автоматизировать в pytest один сквозной сценарий с реальным Codex CLI. Проверить время встречи, перенос на час и повторное чтение в новом процессе.

## Capabilities

### New Capabilities

- `wiki-access` — Codex отвечает по заметкам и редактирует их по прямой просьбе владельца.

### Modified Capabilities

## Impact

На VPS нужны Docker и Compose. Codex CLI и pytest работают в одном контейнере. Личную вики, Telegram и B2 не подключаем.
