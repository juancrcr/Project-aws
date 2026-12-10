#!/usr/bin/env bash
set -uo pipefail

# Membersihkan (stop/clean up) seluruh resource AWS berbayar proyek ini
# (API Gateway jika ada, Lambda Function URL, AWS Lambda, DynamoDB, dan CloudWatch Log Group).
REGION="${AWS_DEFAULT_REGION:-us-east-1}"
TABLE_NAME="equipment-loans"
FUNCTION_NAME="equipment-loans-api"
API_NAME="equipment-loans-http-api"
LOG_GROUP="/aws/lambda/$FUNCTION_NAME"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
EVIDENCE_DIR="$PROJECT_ROOT/evidence"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
REPORT_FILE="$EVIDENCE_DIR/cleanup-verification-$TIMESTAMP.txt"

mkdir -p "$EVIDENCE_DIR"
rm -f "$PROJECT_ROOT/function.zip"

{
  echo "=== AWS RESOURCE CLEANUP VERIFICATION ($TIMESTAMP) ==="
  echo "Region: $REGION"
  echo ""

  echo "1. Memeriksa HTTP API Gateway ($API_NAME)..."
  API_ID=$(aws apigatewayv2 get-apis --region "$REGION" --query "Items[?Name=='$API_NAME'] | [0].ApiId" --output text 2>/dev/null || true)
  if [ -n "$API_ID" ] && [ "$API_ID" != "None" ]; then
    aws apigatewayv2 delete-api --api-id "$API_ID" --region "$REGION" >/dev/null 2>&1 || true
    echo "   -> API Gateway $API_ID dihapus."
  else
    echo "   -> Tidak ada API Gateway aktif."
  fi

  echo "2. Menghapus Lambda Function URL & fungsi Lambda ($FUNCTION_NAME)..."
  aws lambda delete-function-url-config --function-name "$FUNCTION_NAME" --region "$REGION" >/dev/null 2>&1 && \
    echo "   -> Function URL dihapus." || echo "   -> Function URL sudah tidak ada."
  aws lambda delete-function --function-name "$FUNCTION_NAME" --region "$REGION" >/dev/null 2>&1 && \
    echo "   -> Fungsi Lambda dihapus." || echo "   -> Fungsi Lambda sudah tidak ada."

  echo "3. Menghapus tabel DynamoDB ($TABLE_NAME)..."
  if aws dynamodb delete-table --table-name "$TABLE_NAME" --region "$REGION" >/dev/null 2>&1; then
    aws dynamodb wait table-not-exists --table-name "$TABLE_NAME" --region "$REGION" 2>/dev/null || true
    echo "   -> Tabel DynamoDB dihapus."
  else
    echo "   -> Tabel DynamoDB sudah tidak ada."
  fi

  echo "4. Menghapus CloudWatch Log Group ($LOG_GROUP)..."
  aws logs delete-log-group --log-group-name "$LOG_GROUP" --region "$REGION" >/dev/null 2>&1 && \
    echo "   -> CloudWatch Log Group dihapus." || echo "   -> CloudWatch Log Group sudah tidak ada."

  echo "5. Verifikasi akhir..."
  if aws lambda get-function --function-name "$FUNCTION_NAME" --region "$REGION" >/dev/null 2>&1; then
    echo "   -> Lambda masih ada: true"
  else
    echo "   -> Verifikasi Lambda terhapus: true"
  fi
  if aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$REGION" >/dev/null 2>&1; then
    echo "   -> DynamoDB masih ada: true"
  else
    echo "   -> Verifikasi DynamoDB terhapus: true"
  fi
} | tee "$REPORT_FILE"

echo ""
echo "Bukti cleanup tersimpan di: $REPORT_FILE"
