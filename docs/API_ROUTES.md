# API routes

Total JSON API routes: **92**. Base path `/api/v1`. All responses use the error envelope `{"error": {"code", "message", "details"}}`.

## health

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/health` | `readiness` |

## auth

| Method | Path | Handler |
| --- | --- | --- |
| POST | `/api/v1/auth/login` | `login` |
| POST | `/api/v1/auth/logout` | `logout` |
| GET | `/api/v1/auth/me` | `me` |
| POST | `/api/v1/auth/refresh` | `refresh` |
| POST | `/api/v1/auth/register` | `register` |

## users

| Method | Path | Handler |
| --- | --- | --- |
| DELETE | `/api/v1/users/me` | `delete_account` |
| GET | `/api/v1/users/me` | `get_me` |
| GET | `/api/v1/users/me/consents` | `list_consents` |
| POST | `/api/v1/users/me/consents` | `record_consent` |
| GET | `/api/v1/users/me/health-profile` | `get_health_profile` |
| PUT | `/api/v1/users/me/health-profile` | `upsert_health_profile` |

## costs

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/costs/benchmark` | `national_benchmark` |
| GET | `/api/v1/costs/catalog` | `catalog` |
| GET | `/api/v1/costs/data-quality` | `data_quality` |
| POST | `/api/v1/costs/estimate` | `cost_estimate` |
| GET | `/api/v1/costs/history` | `history` |
| GET | `/api/v1/costs/modelled` | `modelled_estimate` |
| GET | `/api/v1/costs/providers` | `providers_for_service` |
| POST | `/api/v1/costs/quote-request` | `request_quote` |
| GET | `/api/v1/costs/sources` | `sources` |

## predictions

| Method | Path | Handler |
| --- | --- | --- |
| POST | `/api/v1/predictions/cost` | `predict_cost` |
| GET | `/api/v1/predictions/model/status` | `get_model_status` |
| GET | `/api/v1/predictions/{prediction_id}` | `get_prediction` |

## comparison

| Method | Path | Handler |
| --- | --- | --- |
| POST | `/api/v1/comparison/hospitals` | `compare_hospitals` |

## hospitals

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/hospitals` | `list_providers` |
| GET | `/api/v1/hospitals/localities` | `localities` |
| GET | `/api/v1/hospitals/nearby` | `nearby` |
| GET | `/api/v1/hospitals/search` | `search_directory` |
| GET | `/api/v1/hospitals/search/cities` | `search_cities` |
| GET | `/api/v1/hospitals/search/states` | `search_states` |
| GET | `/api/v1/hospitals/{provider_id}` | `provider_detail` |
| GET | `/api/v1/hospitals/{provider_id}/doctors` | `provider_doctors` |
| GET | `/api/v1/hospitals/{provider_id}/recommendation` | `provider_recommendation` |
| GET | `/api/v1/hospitals/{provider_id}/services` | `provider_services` |

## emergency

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/emergency/guidance` | `guidance` |
| GET | `/api/v1/emergency/nearby` | `emergency_nearby` |

## assistant

| Method | Path | Handler |
| --- | --- | --- |
| POST | `/api/v1/assistant/chat` | `chat` |
| POST | `/api/v1/assistant/chat/stream` | `chat_stream` (SSE) |
| GET | `/api/v1/assistant/conversations` | `conversations` |
| GET | `/api/v1/assistant/conversations/{conversation_id}` | `conversation` |
| DELETE | `/api/v1/assistant/conversations/{conversation_id}` | `delete_conversation` |
| POST | `/api/v1/assistant/feedback` | `feedback` |
| POST | `/api/v1/assistant/specialty` | `specialty` |
| GET | `/api/v1/assistant/status` | `status` |

## voice

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/voice/status` | `status` |
| POST | `/api/v1/voice/synthesize` | `synthesize` |
| POST | `/api/v1/voice/transcribe` | `transcribe` |
| GET | `/api/v1/voice/unavailable` | `unavailable` |

## reports

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/reports` | `list_reports` |
| POST | `/api/v1/reports/upload` | `upload_report` |
| DELETE | `/api/v1/reports/{report_id}` | `delete_report` |
| GET | `/api/v1/reports/{report_id}` | `get_report` |
| GET | `/api/v1/reports/{report_id}/download` | `download` |
| GET | `/api/v1/reports/{report_id}/download-token` | `download_token` |
| POST | `/api/v1/reports/{report_id}/extract-text` | `extract_from_text` |
| POST | `/api/v1/reports/{report_id}/summarize` | `summarize` |

## plans

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/plans` | `list_plans` |
| POST | `/api/v1/plans` | `create_plan` |
| DELETE | `/api/v1/plans/{plan_id}` | `delete_plan` |
| GET | `/api/v1/plans/{plan_id}` | `get_plan` |
| PUT | `/api/v1/plans/{plan_id}` | `update_plan` |
| GET | `/api/v1/plans/{plan_id}/export.csv` | `export_csv` |
| GET | `/api/v1/plans/{plan_id}/export.pdf` | `export_pdf` |
| POST | `/api/v1/plans/{plan_id}/items` | `add_item` |
| DELETE | `/api/v1/plans/{plan_id}/items/{item_id}` | `delete_item` |
| PUT | `/api/v1/plans/{plan_id}/items/{item_id}` | `update_item` |

## expenses

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/expenses` | `list_expenses` |
| POST | `/api/v1/expenses` | `add_expense` |
| DELETE | `/api/v1/expenses/{expense_id}` | `delete_expense` |

## appointments

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/appointments` | `list_appointments` |
| POST | `/api/v1/appointments` | `create_appointment` |
| DELETE | `/api/v1/appointments/{appointment_id}` | `delete_appointment` |
| PUT | `/api/v1/appointments/{appointment_id}` | `update_appointment` |

## notifications

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/notifications` | `list_notifications` |
| POST | `/api/v1/notifications/{notification_id}/read` | `mark_read` |

## family

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/family` | `family_overview` |
| GET | `/api/v1/family/invites` | `list_invites` |
| POST | `/api/v1/family/invites` | `create_invite` |
| DELETE | `/api/v1/family/invites/{invite_id}` | `revoke_invite` |
| PATCH | `/api/v1/family/members/{link_id}` | `set_permissions` |
| DELETE | `/api/v1/family/members/{link_id}` | `remove_member` |
| POST | `/api/v1/family/invites/accept` | `accept_invite` |
| GET | `/api/v1/family/shared/{owner_id}/reports` | `shared_reports` |
| GET | `/api/v1/family/shared/{owner_id}/plans` | `shared_plans` |
| GET | `/api/v1/family/shared/{owner_id}/appointments` | `shared_appointments` |

## admin

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/v1/admin/ai-monitor` | `ai_monitor` |
| GET | `/api/v1/admin/analytics` | `analytics` |
| GET | `/api/v1/admin/audit-logs` | `list_audit_logs` |
| GET | `/api/v1/admin/feedback` | `list_feedback` |
| POST | `/api/v1/admin/feedback/{feedback_id}/resolve` | `resolve_feedback` |
| GET | `/api/v1/admin/models` | `list_models` |
| POST | `/api/v1/admin/models/train` | `train_models` |
| GET | `/api/v1/admin/pricing` | `list_pricing` |
| POST | `/api/v1/admin/pricing` | `create_pricing` |
| GET | `/api/v1/admin/pricing/queue` | `verification_queue` |
| PUT | `/api/v1/admin/pricing/{record_id}` | `update_pricing` |
| GET | `/api/v1/admin/pricing/{record_id}/history` | `pricing_history` |
| POST | `/api/v1/admin/pricing/{record_id}/verify` | `verify_pricing` |
| GET | `/api/v1/admin/providers` | `list_providers` |
| GET | `/api/v1/admin/quotes` | `list_quotes` |
| POST | `/api/v1/admin/quotes` | `create_quote` |
| POST | `/api/v1/admin/quotes/{quote_id}/approve` | `approve_quote` |
| GET | `/api/v1/admin/sources` | `list_sources` |
| GET | `/api/v1/admin/users` | `list_users` |
| GET | `/api/v1/admin/verification-statuses` | `verification_statuses` |
