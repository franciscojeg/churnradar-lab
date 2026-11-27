# ChurnRadar: agente de IA para riesgo de churn con Amazon Bedrock

Lab de AWS que construye un agente en Amazon Bedrock capaz de analizar las señales de salud de una cuenta SaaS y devolver nivel de riesgo, diagnóstico, plan de acción, área de escalamiento y resumen ejecutivo. El frontend se sirve desde un bucket S3 privado por CloudFront con OAC. El mismo CloudFront enruta `POST /analyze` a una HTTP API.

📝 Artículo paso a paso en dev.to: [ChurnRadar: cómo construí un agente de IA para detectar riesgo de churn con Amazon Bedrock](https://dev.to/franciscojeg78/churnradar-como-construi-un-agente-de-ia-para-detectar-riesgo-de-churn-con-amazon-bedrock-55mk)

![Arquitectura de ChurnRadar](diagram/arquitectura-churnradar.png)

> Lab con reglas de riesgo simples y cuentas ficticias. Sirve para entender el patrón, no es un modelo de churn validado.

## Flujo

1. El usuario abre la URL de CloudFront. Todo el lab vive en ese único dominio.
2. El behavior por defecto sirve `index.html` desde un bucket S3 privado con Origin Access Control.
3. El behavior `/analyze` envía el `POST` a la HTTP API y agrega el header secreto `X-Origin-Verify`.
4. API Gateway (con throttling) invoca la Lambda orquestadora.
5. La orquestadora valida el header e invoca al agente, pasando la cuenta como session attribute `account_data`.
6. El agente llama a sus tres Action Groups, que leen los números desde los atributos de sesión y no desde el texto del modelo.

## Contenido del repositorio

| Ruta | Qué contiene |
|---|---|
| `lambdas/churnradar-calculate-risk/` | Calcula el puntaje y el nivel de riesgo, e informa los campos faltantes |
| `lambdas/churnradar-action-plan/` | Genera el plan de acción según el nivel de riesgo |
| `lambdas/churnradar-escalation/` | Clasifica el área de escalamiento |
| `lambdas/churnradar-orchestrator/` | Valida el header de CloudFront e invoca al agente |
| `frontend/index.html` | Frontend con las tres cuentas demo |
| `agent/instructions.txt` | Instrucciones del agente |
| `agent/function-schemas.json` | Definición de las tres funciones y sus parámetros |
| `data/cuentas_demo.json` | Las tres cuentas ficticias |
| `policies/` | Política IAM de la orquestadora, permiso de Bedrock sobre las Lambdas y bucket policy de referencia para OAC |
| `events/` | Eventos de prueba para cada Lambda y una cuenta con datos incompletos |
| `tests/` | Pruebas locales con Bedrock simulado |
| `diagram/` | Diagrama en PNG y SVG |

Los archivos se llaman `lambda_function.py` para que funcionen con el handler por defecto de la consola (`lambda_function.lambda_handler`).

## Lógica de riesgo

Health score y adopción en escala 0 a 100, NPS de -100 a 100.

| Señal | Puntos |
|---|---|
| Health score menor a 50 | +3 |
| Adopción menor a 30% | +3 |
| NPS negativo | +2 |
| Más de 5 tickets abiertos | +2 |
| Tickets fuera de SLA | +2 |
| Sin reunión en más de 30 días | +1 |
| Enterprise con MRR mayor a USD 2.000 | +1 |

7 puntos o más: **Crítico**. De 4 a 6: **En Riesgo**. Menos de 4: **Saludable**.

## Requisitos

- Cuenta AWS con permisos para Lambda, API Gateway, Bedrock, S3, CloudFront e IAM.
- Región `us-east-1`.
- Formulario de primer uso de Anthropic completado en Bedrock (desde el playground con Claude Haiku 4.5).
- Todo se configura desde la consola. No se necesita CLI ni IaC.

## Setup resumido

El detalle de cada paso está en el artículo.

| Paso | Qué crear | Puntos que no hay que olvidar |
|---|---|---|
| 0 | AWS Budget | Alerta antes de crear recursos |
| 1 | Las tres Lambdas de Action Groups | Timeout 10 s |
| 2 | Agente con Claude Haiku 4.5, permisos de Bedrock en las Lambdas, tres Action Groups, Prepare | Source ARN del agente en cada permiso. Parámetros según `agent/function-schemas.json` |
| 3 | `churnradar-orchestrator` | Variables de entorno, timeout 30 s, política inline `bedrock:InvokeAgent` |
| 4 | HTTP API `churnradar-api` con `POST /analyze` | Throttling en `$default`. Sin CORS |
| 5 | Bucket privado, `index.html`, distribución con OAC, origen de la API con header `X-Origin-Verify`, behavior `/analyze` | Cache policy `CachingDisabled` y origin request policy `AllViewerExceptHostHeader` en `/analyze` |

### Variables de entorno de la orquestadora

| Variable | Valor |
|---|---|
| `AGENT_ID` | ID del agente |
| `AGENT_ALIAS_ID` | `TSTALIASID` (alias de prueba del borrador) |
| `ORIGIN_VERIFY_SECRET` | Valor aleatorio largo. Debe ser idéntico al header `X-Origin-Verify` del origen en CloudFront |

### Placeholders

| Placeholder | Dónde se obtiene | Dónde se reemplaza |
|---|---|---|
| `<YOUR_ACCOUNT_ID>` | Menú de la cuenta en la consola | Políticas en `policies/` |
| `<AGENT_ID>` | Bedrock > Agents > Agent overview | Política de la orquestadora, permiso de las Lambdas y variable `AGENT_ID` |
| `<FUNCTION_NAME>` | Nombre de cada Lambda de Action Group | `policies/action-group-lambda-resource-policy.json` |
| `<YOUR_BUCKET_NAME>` y `<DISTRIBUTION_ID>` | S3 y CloudFront | `policies/s3-bucket-policy-oac.json` (solo referencia: CloudFront la crea por ti) |
| `<ORIGIN_VERIFY_SECRET>` | El valor que generes | `events/orchestrator-http-api.json` si pruebas la orquestadora desde la consola |

## Validación

| Cuenta | Puntaje | Nivel esperado |
|---|---|---|
| Andes Mining Demo | 14 | Crítico |
| Retail Norte Demo | 4 | En Riesgo |
| Logistics Pro Demo | 1 | Saludable |

Además:

1. Con `events/cuenta-incompleta.json` el agente debe indicar que faltan la adopción y el NPS.
2. Un `POST` directo a la URL de API Gateway debe responder `403` con `{"error": "Forbidden"}`.
3. La URL directa del bucket debe responder `AccessDenied`.

El panel Test de la consola de Bedrock no envía atributos de sesión, así que ahí las funciones responden `account_data session attribute is missing`. La prueba real se hace desde el frontend.

## Pruebas locales

```bash
pip install boto3
python -m unittest discover tests
```

Las pruebas simulan el cliente de Bedrock. No usan credenciales ni crean recursos.

## Costos

Menos de USD 1 si limpias al terminar. Ningún recurso cobra por hora. El costo principal es Bedrock: cada análisis hace varias pasadas por el modelo. Revisa los precios vigentes antes de empezar.

## Limitaciones

| Limitación | Mejora para producción |
|---|---|
| Reglas fijas en código | Knowledge Base de Bedrock con los playbooks del equipo |
| Sin autenticación | Cognito más AWS WAF con regla rate-based en CloudFront |
| Secreto estático en variable de entorno | Secrets Manager con rotación |
| Alias `TSTALIASID` | Alias versionado del agente |
| Timeout de 30 s de la HTTP API | Patrón asíncrono o REST API con timeout extendido |
| Configuración manual | La misma arquitectura en CDK o Terraform |

## Limpieza

| # | Recurso | Nota |
|---|---|---|
| 1 | Distribución `churnradar` | **Disable**, esperar y luego **Delete** |
| 2 | Bucket `churnradar-frontend-<sufijo>` | **Empty** y luego **Delete** |
| 3 | API `churnradar-api` | |
| 4 | Agente `churnradar-agent` | |
| 5 | Las cuatro Lambdas `churnradar-*` | |
| 6 | Log groups `/aws/lambda/churnradar-*` | No se borran solos |
| 7 | Roles de IAM de las Lambdas y del agente | No se borran solos |
| 8 | Origin access control de CloudFront | Después de borrar la distribución |
| 9 | Budget (opcional) | |

## Autor

Francisco Escobar, AWS Community Builder (Networking and Content Delivery).

Íconos del diagrama: AWS Architecture Icons (paquete npm `aws-icons`).

## Licencia

[MIT](LICENSE)
