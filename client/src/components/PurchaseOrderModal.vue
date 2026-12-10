<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="isOpen && backlogItem" class="modal-overlay" @click="close">
        <div
          class="modal-container"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
          @click.stop
        >
          <div class="modal-header">
            <h3 :id="titleId" class="modal-title">
              {{ mode === 'view' ? t('purchaseOrder.viewTitle') : t('purchaseOrder.createTitle') }}
            </h3>
            <button class="close-button" :aria-label="t('common.close')" @click="close">
              <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                <path
                  d="M15 5L5 15M5 5L15 15"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                />
              </svg>
            </button>
          </div>

          <div class="modal-body">
            <!-- Backlog item summary -->
            <div class="item-summary">
              <div class="item-summary-main">
                <h4 class="item-name">{{ translateProductName(backlogItem.item_name) }}</h4>
                <div class="item-sku">{{ t('purchaseOrder.sku') }}: {{ backlogItem.item_sku }}</div>
              </div>
              <div class="info-grid compact">
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.order') }}</div>
                  <div class="info-value order-id">{{ backlogItem.order_id }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.shortage') }}</div>
                  <div class="info-value shortage">
                    {{ shortage }} {{ t('purchaseOrder.units') }}
                  </div>
                </div>
              </div>
            </div>

            <!-- View mode -->
            <template v-if="mode === 'view'">
              <div v-if="loading" class="state-message">{{ t('common.loading') }}</div>
              <div v-else-if="loadError" class="error-banner" role="alert">{{ loadError }}</div>
              <div v-else-if="purchaseOrder" class="info-grid">
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.poNumber') }}</div>
                  <div class="info-value order-id">{{ purchaseOrder.id }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.status') }}</div>
                  <div class="info-value">
                    <span class="badge" :class="statusClass(purchaseOrder.status)">{{
                      translateStatus(purchaseOrder.status)
                    }}</span>
                  </div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.supplier') }}</div>
                  <div class="info-value">{{ purchaseOrder.supplier_name }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.quantity') }}</div>
                  <div class="info-value">
                    {{ purchaseOrder.quantity }} {{ t('purchaseOrder.units') }}
                  </div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.unitCost') }}</div>
                  <div class="info-value">{{ formatMoney(purchaseOrder.unit_cost) }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.lineTotal') }}</div>
                  <div class="info-value strong">{{ formatMoney(viewTotal) }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.expectedDelivery') }}</div>
                  <div class="info-value">
                    {{ formatDate(purchaseOrder.expected_delivery_date) }}
                  </div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.createdDate') }}</div>
                  <div class="info-value">{{ formatDate(purchaseOrder.created_date) }}</div>
                </div>
                <div class="info-item full-row">
                  <div class="info-label">{{ t('purchaseOrder.notes') }}</div>
                  <div class="info-value notes">{{ purchaseOrder.notes || '-' }}</div>
                </div>
              </div>
            </template>

            <!-- Create mode -->
            <form v-else :id="formId" class="po-form" novalidate @submit.prevent="submit">
              <div v-if="submitError" class="error-banner" role="alert">{{ submitError }}</div>

              <div class="form-group">
                <label :for="fieldId('supplier')">{{ t('purchaseOrder.supplier') }}</label>
                <input
                  :id="fieldId('supplier')"
                  v-model="form.supplier_name"
                  type="text"
                  maxlength="200"
                  class="form-input"
                  :class="{ invalid: errors.supplier_name }"
                  :placeholder="t('purchaseOrder.supplierPlaceholder')"
                  :disabled="submitting"
                />
                <div v-if="errors.supplier_name" class="field-error">
                  {{ errors.supplier_name }}
                </div>
              </div>

              <div class="form-row">
                <div class="form-group">
                  <label :for="fieldId('quantity')">{{ t('purchaseOrder.quantity') }}</label>
                  <input
                    :id="fieldId('quantity')"
                    v-model="form.quantity"
                    type="number"
                    min="1"
                    step="1"
                    class="form-input"
                    :class="{ invalid: errors.quantity }"
                    :disabled="submitting"
                  />
                  <div v-if="errors.quantity" class="field-error">{{ errors.quantity }}</div>
                </div>

                <div class="form-group">
                  <label :for="fieldId('unit-cost')">{{ t('purchaseOrder.unitCostUsd') }}</label>
                  <input
                    :id="fieldId('unit-cost')"
                    v-model="form.unit_cost"
                    type="number"
                    min="0"
                    step="0.01"
                    class="form-input"
                    :class="{ invalid: errors.unit_cost }"
                    :disabled="submitting"
                  />
                  <div v-if="errors.unit_cost" class="field-error">{{ errors.unit_cost }}</div>
                </div>
              </div>

              <div class="form-group">
                <label :for="fieldId('delivery')">{{ t('purchaseOrder.expectedDelivery') }}</label>
                <input
                  :id="fieldId('delivery')"
                  v-model="form.expected_delivery_date"
                  type="date"
                  class="form-input"
                  :class="{ invalid: errors.expected_delivery_date }"
                  :disabled="submitting"
                />
                <div v-if="errors.expected_delivery_date" class="field-error">
                  {{ errors.expected_delivery_date }}
                </div>
              </div>

              <div class="form-group">
                <label :for="fieldId('notes')">
                  {{ t('purchaseOrder.notes') }}
                  <span class="optional">({{ t('purchaseOrder.optional') }})</span>
                </label>
                <textarea
                  :id="fieldId('notes')"
                  v-model="form.notes"
                  rows="3"
                  maxlength="500"
                  class="form-input"
                  :class="{ invalid: errors.notes }"
                  :disabled="submitting"
                ></textarea>
                <div class="field-footer">
                  <div v-if="errors.notes" class="field-error">{{ errors.notes }}</div>
                  <div class="char-count">{{ form.notes.length }}/500</div>
                </div>
              </div>

              <div class="total-preview">
                <span class="info-label">{{ t('purchaseOrder.lineTotal') }}</span>
                <span class="total-value">{{ formTotalLabel }}</span>
              </div>
            </form>
          </div>

          <div class="modal-footer">
            <button type="button" class="btn-secondary" @click="close">
              {{ mode === 'view' ? t('common.close') : t('common.cancel') }}
            </button>
            <button
              v-if="mode !== 'view'"
              type="submit"
              class="btn-primary"
              :form="formId"
              :disabled="submitting"
            >
              {{ submitting ? t('purchaseOrder.submitting') : t('purchaseOrder.submit') }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script>
import { ref, reactive, computed, watch, onBeforeUnmount } from 'vue';
import { api } from '../api';
import { useI18n } from '../composables/useI18n';
import { formatCurrencyWithDecimals } from '../utils/currency';

let instanceCounter = 0;
const MAX_UNIT_COST = 1000000;

export default {
  name: 'PurchaseOrderModal',
  props: {
    isOpen: {
      type: Boolean,
      default: false,
    },
    backlogItem: {
      type: Object,
      default: null,
    },
    mode: {
      type: String,
      default: 'create',
      validator: (value) => ['create', 'view'].includes(value),
    },
  },
  emits: ['close', 'po-created'],
  setup(props, { emit }) {
    const { t, currentLocale, currentCurrency, translateProductName } = useI18n();

    instanceCounter += 1;
    const uid = `po-modal-${instanceCounter}`;
    const titleId = `${uid}-title`;
    const formId = `${uid}-form`;
    const fieldId = (name) => `${uid}-${name}`;

    // View mode state
    const purchaseOrder = ref(null);
    const loading = ref(false);
    const loadError = ref(null);
    let loadToken = 0;

    // Create mode state
    const form = reactive({
      supplier_name: '',
      quantity: '',
      unit_cost: '',
      expected_delivery_date: '',
      notes: '',
    });
    const errors = reactive({});
    const submitError = ref(null);
    const submitting = ref(false);

    const shortage = computed(() => {
      if (!props.backlogItem) return 0;
      const needed = Number(props.backlogItem.quantity_needed) || 0;
      const available = Number(props.backlogItem.quantity_available) || 0;
      return Math.max(needed - available, 0);
    });

    const formatMoney = (amount) => {
      const value = Number(amount);
      if (!Number.isFinite(value)) return '-';
      return formatCurrencyWithDecimals(value, currentCurrency.value, 2);
    };

    const formatDate = (dateString) => {
      if (!dateString) return '-';
      // Date-only strings are parsed as UTC by Date; force local midnight to avoid off-by-one days
      const normalized = /^\d{4}-\d{2}-\d{2}$/.test(dateString)
        ? `${dateString}T00:00:00`
        : dateString;
      const date = new Date(normalized);
      if (isNaN(date.getTime())) return '-';
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US';
      return date.toLocaleDateString(locale, { month: 'short', day: 'numeric', year: 'numeric' });
    };

    const translateStatus = (status) => {
      if (!status) return '-';
      const key = `purchaseOrder.statuses.${String(status).toLowerCase()}`;
      const label = t(key);
      return label === key ? status : label;
    };

    const statusClass = (status) => {
      const value = String(status || '').toLowerCase();
      if (value === 'pending') return 'warning';
      if (value === 'received' || value === 'delivered') return 'success';
      return 'info';
    };

    const viewTotal = computed(() => {
      if (!purchaseOrder.value) return 0;
      return Number(purchaseOrder.value.quantity) * Number(purchaseOrder.value.unit_cost);
    });

    const formTotalLabel = computed(() => {
      const quantity = Number(form.quantity);
      const unitCost = Number(form.unit_cost);
      if (
        form.quantity === '' ||
        form.unit_cost === '' ||
        !Number.isFinite(quantity) ||
        !Number.isFinite(unitCost)
      ) {
        return '-';
      }
      return formatMoney(quantity * unitCost);
    });

    const clearErrors = () => {
      Object.keys(errors).forEach((key) => delete errors[key]);
    };

    const resetForm = () => {
      form.supplier_name = '';
      form.quantity = shortage.value > 0 ? String(shortage.value) : '';
      form.unit_cost = '';
      form.expected_delivery_date = '';
      form.notes = '';
      clearErrors();
      submitError.value = null;
      submitting.value = false;
    };

    const validate = () => {
      clearErrors();

      const supplier = form.supplier_name.trim();
      if (!supplier) {
        errors.supplier_name = t('purchaseOrder.errors.supplierRequired');
      } else if (supplier.length > 200) {
        errors.supplier_name = t('purchaseOrder.errors.supplierTooLong');
      }

      const quantity = Number(form.quantity);
      if (form.quantity === '' || !Number.isInteger(quantity) || quantity <= 0) {
        errors.quantity = t('purchaseOrder.errors.quantityInvalid');
      }

      const unitCost = Number(form.unit_cost);
      if (form.unit_cost === '' || !Number.isFinite(unitCost)) {
        errors.unit_cost = t('purchaseOrder.errors.unitCostRequired');
      } else if (unitCost < 0) {
        errors.unit_cost = t('purchaseOrder.errors.unitCostNegative');
      } else if (unitCost > MAX_UNIT_COST) {
        errors.unit_cost = t('purchaseOrder.errors.unitCostTooHigh');
      }

      if (!form.expected_delivery_date) {
        errors.expected_delivery_date = t('purchaseOrder.errors.deliveryRequired');
      } else if (isNaN(new Date(`${form.expected_delivery_date}T00:00:00`).getTime())) {
        errors.expected_delivery_date = t('purchaseOrder.errors.deliveryInvalid');
      }

      if (form.notes.length > 500) {
        errors.notes = t('purchaseOrder.errors.notesTooLong');
      }

      return Object.keys(errors).length === 0;
    };

    const extractServerError = (err) => {
      const status = err && err.response && err.response.status;
      const detail = err && err.response && err.response.data && err.response.data.detail;

      if (status === 409) {
        return typeof detail === 'string' && detail
          ? detail
          : t('purchaseOrder.errors.alreadyExists');
      }
      if (Array.isArray(detail)) {
        const messages = detail.map((entry) => {
          if (!entry || typeof entry !== 'object') return String(entry);
          const field = Array.isArray(entry.loc)
            ? entry.loc.filter((part) => part !== 'body').join('.')
            : '';
          return field ? `${field}: ${entry.msg}` : entry.msg;
        });
        return messages.join(' | ');
      }
      if (typeof detail === 'string' && detail) return detail;
      if (detail && typeof detail === 'object') return JSON.stringify(detail);
      return t('purchaseOrder.errors.submitFailed');
    };

    const submit = async () => {
      if (submitting.value || !props.backlogItem) return;
      submitError.value = null;
      if (!validate()) return;

      const notes = form.notes.trim();
      const payload = {
        backlog_item_id: props.backlogItem.id,
        supplier_name: form.supplier_name.trim(),
        quantity: Number(form.quantity),
        unit_cost: Number(form.unit_cost),
        expected_delivery_date: form.expected_delivery_date,
        notes: notes ? notes : null,
      };

      submitting.value = true;
      try {
        const result = await api.createPurchaseOrder(payload);
        emit('po-created', result);
      } catch (err) {
        console.error('Failed to create purchase order:', err);
        submitError.value = extractServerError(err);
      } finally {
        submitting.value = false;
      }
    };

    const loadPurchaseOrder = async () => {
      const token = ++loadToken;
      purchaseOrder.value = null;
      loadError.value = null;
      loading.value = true;
      try {
        const result = await api.getPurchaseOrderByBacklogItem(props.backlogItem.id);
        if (token !== loadToken) return;
        purchaseOrder.value = result;
      } catch (err) {
        if (token !== loadToken) return;
        console.error('Failed to load purchase order:', err);
        const status = err && err.response && err.response.status;
        loadError.value =
          status === 404
            ? t('purchaseOrder.errors.notFound')
            : t('purchaseOrder.errors.loadFailed');
      } finally {
        if (token === loadToken) loading.value = false;
      }
    };

    const close = () => {
      emit('close');
    };

    const onKeydown = (event) => {
      if (event.key === 'Escape') close();
    };

    // (Re)initialise whenever the modal opens or its subject changes
    watch(
      () => [props.isOpen, props.backlogItem, props.mode],
      ([isOpen, item, mode]) => {
        if (!isOpen || !item) {
          loadToken += 1;
          return;
        }
        if (mode === 'view') {
          loadPurchaseOrder();
        } else {
          loadToken += 1;
          resetForm();
        }
      },
      { immediate: true }
    );

    watch(
      () => props.isOpen,
      (isOpen) => {
        if (isOpen) {
          document.addEventListener('keydown', onKeydown);
        } else {
          document.removeEventListener('keydown', onKeydown);
        }
      },
      { immediate: true }
    );

    onBeforeUnmount(() => {
      document.removeEventListener('keydown', onKeydown);
    });

    return {
      t,
      translateProductName,
      titleId,
      formId,
      fieldId,
      purchaseOrder,
      loading,
      loadError,
      form,
      errors,
      submitError,
      submitting,
      shortage,
      viewTotal,
      formTotalLabel,
      formatMoney,
      formatDate,
      translateStatus,
      statusClass,
      submit,
      close,
    };
  },
};
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
  padding: 1rem;
}

.modal-container {
  background: white;
  border-radius: 12px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.15);
  max-width: 700px;
  width: 100%;
  max-height: 90vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1.5rem;
  border-bottom: 1px solid #e2e8f0;
}

.modal-title {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.025em;
}

.close-button {
  background: none;
  border: none;
  color: #64748b;
  cursor: pointer;
  padding: 0.5rem;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.close-button:hover {
  background: #f1f5f9;
  color: #0f172a;
}

.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 2rem;
}

.item-summary {
  padding-bottom: 1.5rem;
  border-bottom: 1px solid #e2e8f0;
  margin-bottom: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.item-name {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
  margin: 0 0 0.375rem 0;
}

.item-sku {
  font-size: 0.875rem;
  color: #64748b;
  font-family: 'Monaco', 'Courier New', monospace;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 1.5rem;
}

.info-grid.compact {
  gap: 1rem;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-width: 0;
}

.info-item.full-row {
  grid-column: 1 / -1;
}

.info-label {
  font-size: 0.813rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748b;
}

.info-value {
  font-size: 0.938rem;
  color: #0f172a;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.info-value.order-id {
  font-family: 'Monaco', 'Courier New', monospace;
  color: #2563eb;
}

.info-value.shortage {
  color: #dc2626;
  font-weight: 700;
}

.info-value.strong {
  font-weight: 700;
}

.info-value.notes {
  white-space: pre-wrap;
  font-weight: 400;
}

.badge {
  display: inline-block;
  padding: 0.25rem 0.625rem;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: capitalize;
}

.badge.warning {
  background: #fed7aa;
  color: #92400e;
}

.badge.success {
  background: #d1fae5;
  color: #065f46;
}

.badge.info {
  background: #dbeafe;
  color: #1e40af;
}

.state-message {
  text-align: center;
  padding: 2rem;
  color: #64748b;
}

.error-banner {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
  border-radius: 8px;
  padding: 0.75rem 1rem;
  font-size: 0.875rem;
  margin-bottom: 1rem;
}

.po-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.po-form .error-banner {
  margin-bottom: 0;
}

.form-row {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 1rem;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  min-width: 0;
}

label {
  font-size: 0.813rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748b;
}

.optional {
  text-transform: none;
  letter-spacing: normal;
  font-weight: 400;
}

.form-input {
  padding: 0.625rem 0.75rem;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 0.938rem;
  color: #0f172a;
  background: white;
  font-family: inherit;
  transition: border-color 0.15s ease;
  width: 100%;
  box-sizing: border-box;
}

.form-input:focus {
  outline: none;
  border-color: #3b82f6;
}

.form-input.invalid {
  border-color: #dc2626;
}

.form-input:disabled {
  background: #f8fafc;
  cursor: not-allowed;
}

textarea.form-input {
  resize: vertical;
}

.field-error {
  font-size: 0.813rem;
  color: #dc2626;
}

.field-footer {
  display: flex;
  justify-content: space-between;
  gap: 0.5rem;
}

.char-count {
  margin-left: auto;
  font-size: 0.75rem;
  color: #64748b;
}

.total-preview {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.875rem 1rem;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.total-value {
  font-size: 1.125rem;
  font-weight: 700;
  color: #0f172a;
}

.modal-footer {
  padding: 1.5rem;
  border-top: 1px solid #e2e8f0;
  display: flex;
  justify-content: flex-end;
  gap: 0.75rem;
}

.btn-secondary {
  padding: 0.625rem 1.25rem;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-weight: 500;
  font-size: 0.875rem;
  color: #334155;
  cursor: pointer;
  transition: all 0.15s ease;
  font-family: inherit;
}

.btn-secondary:hover {
  background: #e2e8f0;
  border-color: #cbd5e1;
}

.btn-primary {
  padding: 0.625rem 1.25rem;
  background: #3b82f6;
  border: 1px solid #3b82f6;
  border-radius: 8px;
  font-weight: 600;
  font-size: 0.875rem;
  color: white;
  cursor: pointer;
  transition: all 0.15s ease;
  font-family: inherit;
}

.btn-primary:hover:not(:disabled) {
  background: #2563eb;
  border-color: #2563eb;
}

.btn-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

@media (max-width: 520px) {
  .form-row {
    grid-template-columns: 1fr;
  }
}

/* Modal transition animations */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-active .modal-container,
.modal-leave-active .modal-container {
  transition: transform 0.2s ease;
}

.modal-enter-from .modal-container,
.modal-leave-to .modal-container {
  transform: scale(0.95);
}
</style>
