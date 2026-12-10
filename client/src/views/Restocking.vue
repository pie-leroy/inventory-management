<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error" role="alert">{{ error }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="budget-header">
          <label class="budget-label" for="budget-slider">{{ t('restocking.budget') }}</label>
          <div class="budget-value">{{ formatCurrency(budget, currentCurrency) }}</div>
        </div>
        <input
          id="budget-slider"
          class="budget-slider"
          type="range"
          :min="0"
          :max="maxBudget"
          :step="step"
          :value="budget"
          :disabled="placing"
          :style="{ '--fill': sliderFill + '%' }"
          :aria-valuetext="formatCurrency(budget, currentCurrency)"
          @input="onBudgetInput"
        />
        <div class="budget-range">
          <span>{{ formatCurrency(0, currentCurrency) }}</span>
          <span>{{ formatCurrency(maxBudget, currentCurrency) }}</span>
        </div>
        <p class="budget-hint">{{ t('restocking.budgetHint') }}</p>
      </div>

      <div v-if="reloadError" class="error" role="alert">{{ reloadError }}</div>

      <div :class="['results', { stale: pending }]" :aria-busy="pending ? 'true' : 'false'">
        <div class="stats-grid">
          <div class="stat-card info">
            <div class="stat-label">{{ t('restocking.budget') }}</div>
            <div class="stat-value">
              {{ formatCurrency(recommendation.budget, currentCurrency) }}
            </div>
          </div>
          <div class="stat-card success">
            <div class="stat-label">{{ t('restocking.spent') }}</div>
            <div class="stat-value">
              {{ formatCurrency(recommendation.total_cost, currentCurrency) }}
            </div>
          </div>
          <div class="stat-card">
            <div class="stat-label">{{ t('restocking.remaining') }}</div>
            <div class="stat-value">
              {{ formatCurrency(recommendation.remaining_budget, currentCurrency) }}
            </div>
          </div>
          <div class="stat-card warning">
            <div class="stat-label">{{ t('restocking.fullRestockCost') }}</div>
            <div class="stat-value">
              {{ formatCurrency(recommendation.full_restock_cost, currentCurrency) }}
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">{{ t('restocking.recommendations') }}</h3>
          </div>

          <div v-if="lines.length === 0" class="empty-state">{{ t('restocking.empty') }}</div>
          <div v-else class="table-container">
            <table>
              <thead>
                <tr>
                  <th>{{ t('restocking.table.sku') }}</th>
                  <th>{{ t('restocking.table.itemName') }}</th>
                  <th>{{ t('restocking.table.trend') }}</th>
                  <th class="num">{{ t('restocking.table.shortfall') }}</th>
                  <th class="num">{{ t('restocking.table.quantity') }}</th>
                  <th class="num">{{ t('restocking.table.unitCost') }}</th>
                  <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                  <th>{{ t('restocking.table.supplier') }}</th>
                  <th class="num">{{ t('restocking.table.leadTime') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="line in lines" :key="line.item_sku">
                  <td>
                    <strong>{{ line.item_sku }}</strong>
                  </td>
                  <td>{{ line.item_name }}</td>
                  <td>
                    <span :class="['badge', line.trend]">{{ t('trends.' + line.trend) }}</span>
                  </td>
                  <td class="num">{{ line.shortfall }}</td>
                  <td class="num">
                    <strong>{{ line.quantity }}</strong>
                    <span
                      v-if="line.is_partial"
                      class="badge warning partial-badge"
                      :title="t('restocking.partialHint')"
                      >{{ t('restocking.partial') }}</span
                    >
                  </td>
                  <td class="num">
                    {{ formatCurrencyWithDecimals(line.unit_cost, currentCurrency, 2) }}
                  </td>
                  <td class="num">
                    <strong>{{ formatCurrency(line.line_total, currentCurrency) }}</strong>
                  </td>
                  <td>{{ line.supplier_name }}</td>
                  <td class="num">{{ t('restocking.days', { count: line.lead_time_days }) }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="order-footer">
            <div v-if="lines.length > 0" class="lead-time">
              {{ t('restocking.orderLeadTime') }}:
              <strong>{{ t('restocking.days', { count: orderLeadTime }) }}</strong>
            </div>
            <button
              type="button"
              class="place-order-btn"
              :disabled="!canPlaceOrder"
              @click="placeOrder"
            >
              {{ placing ? t('restocking.placing') : t('restocking.placeOrder') }}
            </button>
          </div>
        </div>
      </div>

      <div v-if="orderResult" class="success-box" role="status">
        <span>{{
          t('restocking.orderPlaced', {
            id: orderResult.id,
            date: orderResult.date,
            days: orderResult.days,
          })
        }}</span>
        <router-link to="/orders" class="success-link">{{
          t('restocking.viewOrders')
        }}</router-link>
      </div>
      <div v-if="orderError" class="error" role="alert">{{ orderError }}</div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue';
import { api } from '../api';
import { useI18n } from '../composables/useI18n';
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency';

const DEBOUNCE_MS = 250;
const STEP = 500;
const MAX_ROUNDING = 1000;

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale } = useI18n();

    const loading = ref(true);
    const error = ref(null);
    const reloadError = ref(null);

    const maxBudget = ref(MAX_ROUNDING);
    const budget = ref(0);
    const recommendation = ref(null);
    // Budget the displayed recommendation was computed for
    const recommendedFor = ref(0);
    const pending = ref(false);

    const placing = ref(false);
    const orderResult = ref(null);
    const orderError = ref(null);

    let debounceTimer = null;
    let requestCounter = 0;

    const lines = computed(() => (recommendation.value ? recommendation.value.lines : []));

    const orderLeadTime = computed(() =>
      lines.value.reduce((max, l) => Math.max(max, Number(l.lead_time_days) || 0), 0)
    );

    const sliderFill = computed(() =>
      maxBudget.value > 0 ? Math.min(100, Math.max(0, (budget.value / maxBudget.value) * 100)) : 0
    );

    // Once an order is placed the button stays disabled until the budget changes,
    // otherwise the same recommendation could be submitted twice by mistake.
    const canPlaceOrder = computed(
      () => lines.value.length > 0 && !placing.value && !pending.value && !orderResult.value
    );

    const clearDebounce = () => {
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
      }
    };

    const loadRecommendations = async (requestedBudget) => {
      const requestId = ++requestCounter;
      pending.value = true;
      try {
        const data = await api.getRestockRecommendations(requestedBudget);
        if (requestId !== requestCounter) return false;
        recommendation.value = data;
        recommendedFor.value = requestedBudget;
        reloadError.value = null;
        return true;
      } catch (err) {
        if (requestId !== requestCounter) return false;
        console.error('Restocking load error:', err);
        throw err;
      } finally {
        if (requestId === requestCounter) pending.value = false;
      }
    };

    const reloadInline = async (requestedBudget) => {
      try {
        await loadRecommendations(requestedBudget);
      } catch (err) {
        reloadError.value = t('restocking.loadError') + ': ' + err.message;
      }
    };

    const scheduleReload = () => {
      clearDebounce();
      // Invalidate any request still in flight: its result is for an outdated budget
      requestCounter++;
      pending.value = true;
      debounceTimer = setTimeout(() => {
        debounceTimer = null;
        reloadInline(budget.value);
      }, DEBOUNCE_MS);
    };

    const onBudgetInput = (event) => {
      const value = Number(event.target.value);
      if (!Number.isFinite(value) || value < 0) return;
      budget.value = value;
      orderResult.value = null;
      orderError.value = null;
      scheduleReload();
    };

    const initialLoad = async () => {
      try {
        loading.value = true;
        error.value = null;
        const probe = await api.getRestockRecommendations(0);
        const fullCost = Number(probe.full_restock_cost) || 0;
        const max = Math.ceil(fullCost / MAX_ROUNDING) * MAX_ROUNDING || MAX_ROUNDING;
        maxBudget.value = max;
        budget.value = Math.min(max, Math.round((max * 0.5) / STEP) * STEP);
        await loadRecommendations(budget.value);
        if (!recommendation.value) {
          // Superseded request (should not happen during the initial load)
          recommendation.value = probe;
          recommendedFor.value = 0;
        }
      } catch (err) {
        error.value = t('restocking.loadError') + ': ' + err.message;
      } finally {
        loading.value = false;
      }
    };

    const getErrorDetail = (err) => {
      const detail = err && err.response && err.response.data && err.response.data.detail;
      return typeof detail === 'string' ? detail : null;
    };

    const formatDate = (dateString) => {
      if (!dateString) return '-';
      const date = new Date(dateString);
      if (isNaN(date.getTime())) return String(dateString);
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US';
      const options = /^\d{4}-\d{2}-\d{2}$/.test(dateString) ? { timeZone: 'UTC' } : undefined;
      return date.toLocaleDateString(locale, options);
    };

    const placeOrder = async () => {
      if (!canPlaceOrder.value) return;
      placing.value = true;
      orderResult.value = null;
      orderError.value = null;
      try {
        const result = await api.createRestockOrder({
          items: lines.value.map((l) => ({ item_sku: l.item_sku, quantity: l.quantity })),
          budget: recommendedFor.value,
        });
        orderResult.value = {
          id: result.id,
          date: formatDate(result.expected_delivery),
          days: result.lead_time_days,
        };
        clearDebounce();
        await reloadInline(budget.value);
      } catch (err) {
        console.error('Restock order error:', err);
        const detail = getErrorDetail(err);
        orderError.value = detail
          ? `${t('restocking.orderError')}: ${detail}`
          : t('restocking.orderError');
      } finally {
        placing.value = false;
      }
    };

    onMounted(initialLoad);

    onBeforeUnmount(() => {
      clearDebounce();
      // Invalidate any in-flight request
      requestCounter++;
    });

    return {
      t,
      currentCurrency,
      formatCurrency,
      formatCurrencyWithDecimals,
      loading,
      error,
      reloadError,
      maxBudget,
      budget,
      step: STEP,
      sliderFill,
      recommendation,
      lines,
      orderLeadTime,
      pending,
      placing,
      canPlaceOrder,
      orderResult,
      orderError,
      onBudgetInput,
      placeOrder,
    };
  },
};
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.5rem;
}

.budget-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  margin-bottom: 1rem;
}

.budget-label {
  font-size: 0.875rem;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.budget-value {
  font-size: 2.25rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.025em;
}

.budget-slider {
  --fill: 50%;
  -webkit-appearance: none;
  appearance: none;
  display: block;
  width: 100%;
  height: 8px;
  margin: 0.5rem 0;
  border-radius: 4px;
  background: linear-gradient(to right, #2563eb var(--fill), #e2e8f0 var(--fill));
  cursor: pointer;
}

.budget-slider:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.budget-slider::-webkit-slider-runnable-track {
  height: 8px;
  border-radius: 4px;
  background: transparent;
}

.budget-slider::-moz-range-track {
  height: 8px;
  border-radius: 4px;
  background: transparent;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 22px;
  height: 22px;
  margin-top: -7px;
  border-radius: 50%;
  background: white;
  border: 2px solid #2563eb;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.25);
}

.budget-slider::-moz-range-thumb {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: white;
  border: 2px solid #2563eb;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.25);
}

.budget-slider:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 6px;
}

.budget-range {
  display: flex;
  justify-content: space-between;
  font-size: 0.813rem;
  color: #64748b;
}

.budget-hint {
  margin: 0.75rem 0 0;
  font-size: 0.875rem;
  color: #64748b;
}

.results {
  transition: opacity 0.15s ease;
}

.results.stale {
  opacity: 0.6;
}

.num {
  text-align: right;
  white-space: nowrap;
}

.partial-badge {
  margin-left: 0.5rem;
  cursor: help;
}

.empty-state {
  padding: 2rem 1rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

.order-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 1rem;
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid #f1f5f9;
}

.lead-time {
  font-size: 0.875rem;
  color: #64748b;
}

.lead-time strong {
  color: #0f172a;
}

.place-order-btn {
  margin-left: auto;
  padding: 0.625rem 1.5rem;
  background: #2563eb;
  color: white;
  border: 1px solid #2563eb;
  border-radius: 8px;
  font-size: 0.938rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition:
    background 0.2s ease,
    border-color 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}

.place-order-btn:focus-visible {
  outline: 2px solid #0f172a;
  outline-offset: 2px;
}

.place-order-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.success-box {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #166534;
  padding: 1rem;
  border-radius: 8px;
  margin: 1rem 0;
  font-size: 0.938rem;
}

.success-link {
  color: #166534;
  font-weight: 600;
  text-decoration: underline;
}

.success-link:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}
</style>
