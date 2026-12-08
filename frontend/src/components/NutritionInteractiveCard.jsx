import React, { useEffect, useMemo, useState } from 'react';
import { FiSliders, FiRotateCcw, FiInfo } from 'react-icons/fi';

const INGREDIENT_REF = {
  cooked_rice: { cal: 130, carb: 28.2, prot: 2.7, fat: 0.3, sat: 0.08, fib: 0.4, sod: 2.0 },
  cooked_chicken: { cal: 184, carb: 0.0, prot: 24.8, fat: 8.9, sat: 2.4, fib: 0.0, sod: 82.0 },
  fried_chicken: { cal: 246, carb: 6.2, prot: 22.4, fat: 14.5, sat: 3.8, fib: 0.3, sod: 520.0 },
  cooked_mutton: { cal: 218, carb: 0.0, prot: 25.6, fat: 12.1, sat: 4.9, fib: 0.0, sod: 72.0 },
  cooked_prawn: { cal: 99, carb: 0.2, prot: 24.0, fat: 0.3, sat: 0.1, fib: 0.0, sod: 111.0 },
  boiled_egg: { cal: 155, carb: 1.1, prot: 12.6, fat: 10.6, sat: 3.3, fib: 0.0, sod: 124.0 },
  oil_ghee: { cal: 884, carb: 0.0, prot: 0.0, fat: 99.8, sat: 46.5, fib: 0.0, sod: 0.0 },
  masala_veg: { cal: 82, carb: 14.2, prot: 2.4, fat: 1.4, sat: 0.4, fib: 2.8, sod: 680.0 },
};

function proteinRefForDish(dishKey) {
  if (dishKey === 'mutton_biryani') return INGREDIENT_REF.cooked_mutton;
  if (dishKey === 'prawn_biryani') return INGREDIENT_REF.cooked_prawn;
  if (dishKey === 'chicken_fry') return INGREDIENT_REF.fried_chicken;
  return INGREDIENT_REF.cooked_chicken;
}

const NutritionInteractiveCard = ({ baseEstimate, t, onNutritionChange }) => {
  const initialWeight = Number(baseEstimate?.serving_weight_g || 250);
  const baseComps = baseEstimate?.ingredients_breakdown_g || {
    rice_g: 150,
    meat_or_protein_g: 55,
    oil_ghee_g: 11,
    egg_count: 0,
    masala_vegetables_g: 34,
  };

  const [servingG, setServingG] = useState(initialWeight);
  const [customInput, setCustomInput] = useState(String(initialWeight));
  const [adjusting, setAdjusting] = useState(false);
  const [riceG, setRiceG] = useState(Number(baseComps.rice_g || 0));
  const [proteinG, setProteinG] = useState(Number(baseComps.meat_or_protein_g || 0));
  const [oilG, setOilG] = useState(Number(baseComps.oil_ghee_g || 0));
  const [eggCnt, setEggCnt] = useState(Number(baseComps.egg_count || 0));
  const [otherG, setOtherG] = useState(Number(baseComps.masala_vegetables_g || 0));

  const applyPresetWeight = (w) => {
    const clamped = Math.max(50, Math.min(2000, Number(w) || 250));
    const factor = clamped / Math.max(1, initialWeight);
    setServingG(clamped);
    setCustomInput(String(Math.round(clamped)));
    setRiceG(Math.round(Number(baseComps.rice_g || 0) * factor * 10) / 10);
    setProteinG(Math.round(Number(baseComps.meat_or_protein_g || 0) * factor * 10) / 10);
    setOilG(Math.round(Number(baseComps.oil_ghee_g || 0) * factor * 10) / 10);
    setEggCnt(Math.round(Number(baseComps.egg_count || 0) * factor * 10) / 10);
    setOtherG(Math.round(Number(baseComps.masala_vegetables_g || 0) * factor * 10) / 10);
  };

  const handleReset = () => {
    setAdjusting(false);
    applyPresetWeight(initialWeight);
  };

  const calculated = useMemo(() => {
    const pRef = proteinRefForDish(baseEstimate?.dish_key);
    const items = [
      [INGREDIENT_REF.cooked_rice, Math.max(0, riceG)],
      [pRef, Math.max(0, proteinG)],
      [INGREDIENT_REF.oil_ghee, Math.max(0, oilG)],
      [INGREDIENT_REF.boiled_egg, Math.max(0, eggCnt) * 50],
      [INGREDIENT_REF.masala_veg, Math.max(0, otherG)],
    ];
    const totals = { calories_kcal: 0, carbohydrates_g: 0, protein_g: 0, fat_g: 0, saturated_fat_g: 0, dietary_fiber_g: 0, sodium_mg: 0 };
    let totalW = 0;
    for (const [ref, g] of items) {
      totalW += g;
      const f = g / 100;
      totals.calories_kcal += ref.cal * f;
      totals.carbohydrates_g += ref.carb * f;
      totals.protein_g += ref.prot * f;
      totals.fat_g += ref.fat * f;
      totals.saturated_fat_g += ref.sat * f;
      totals.dietary_fiber_g += ref.fib * f;
      totals.sodium_mg += ref.sod * f;
    }
    const denom = Math.max(1, totalW / 100);
    const per100g = {
      calories_kcal: Math.round(totals.calories_kcal / denom),
      carbohydrates_g: Math.round((totals.carbohydrates_g / denom) * 10) / 10,
      protein_g: Math.round((totals.protein_g / denom) * 10) / 10,
      fat_g: Math.round((totals.fat_g / denom) * 10) / 10,
      saturated_fat_g: Math.round((totals.saturated_fat_g / denom) * 10) / 10,
      dietary_fiber_g: Math.round((totals.dietary_fiber_g / denom) * 10) / 10,
      sodium_mg: Math.round(totals.sodium_mg / denom),
    };
    const perServing = {
      calories_kcal: Math.round(totals.calories_kcal * 10) / 10,
      carbohydrates_g: Math.round(totals.carbohydrates_g * 10) / 10,
      protein_g: Math.round(totals.protein_g * 10) / 10,
      fat_g: Math.round(totals.fat_g * 10) / 10,
      saturated_fat_g: Math.round(totals.saturated_fat_g * 10) / 10,
      dietary_fiber_g: Math.round(totals.dietary_fiber_g * 10) / 10,
      sodium_mg: Math.round(totals.sodium_mg),
    };
    const cCal = perServing.carbohydrates_g * 4;
    const pCal = perServing.protein_g * 4;
    const fCal = perServing.fat_g * 9;
    const totCal = Math.max(1, cCal + pCal + fCal);
    const res = {
      ...baseEstimate,
      serving_weight_g: Math.round(totalW * 10) / 10,
      per_100g: per100g,
      per_serving: perServing,
      estimated_calorie_range_kcal: {
        min: Math.round(perServing.calories_kcal * 0.82),
        max: Math.round(perServing.calories_kcal * 1.18),
      },
      macro_caloric_split_pct: {
        carbohydrates_pct: Math.round((cCal / totCal) * 1000) / 10,
        protein_pct: Math.round((pCal / totCal) * 1000) / 10,
        fat_pct: Math.round((fCal / totCal) * 1000) / 10,
      },
    };
    return res;
  }, [baseEstimate, riceG, proteinG, oilG, eggCnt, otherG]);

  useEffect(() => {
    if (onNutritionChange) onNutritionChange(calculated);
  }, [calculated, onNutritionChange]);

  const split = calculated.macro_caloric_split_pct;
  const ps = calculated.per_serving;
  const p100 = calculated.per_100g;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {/* Serving Presets + Custom Weight */}
      <div>
        <span style={{ color: '#94a3b8', fontSize: '0.82rem', display: 'block', marginBottom: '8px', textTransform: 'uppercase' }}>
          {t.servingSizeLabel}
        </span>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
          {[100, 250, 350, 500].map((w) => (
            <button
              key={w}
              type="button"
              data-testid={`serving-preset-${w}`}
              className={`btn ${Math.round(servingG) === w && !adjusting ? 'btn-primary' : 'btn-secondary'}`}
              style={{ padding: '6px 14px', fontSize: '0.88rem' }}
              onClick={() => { setAdjusting(false); applyPresetWeight(w); }}
            >
              {w}g
            </button>
          ))}
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <input
              type="number"
              min="50"
              max="2000"
              data-testid="serving-custom-input"
              value={customInput}
              placeholder={t.customWeightPlaceholder}
              onChange={(e) => {
                setCustomInput(e.target.value);
                const val = parseFloat(e.target.value);
                if (!Number.isNaN(val) && val >= 50 && val <= 2000) {
                  setAdjusting(false);
                  applyPresetWeight(val);
                }
              }}
              className="input-field"
              style={{ width: '96px', margin: 0, padding: '6px 10px', fontSize: '0.88rem' }}
            />
            <span style={{ color: '#94a3b8', fontSize: '0.85rem' }}>g</span>
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            style={{ padding: '6px 12px', fontSize: '0.84rem', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
            onClick={() => setAdjusting((v) => !v)}
          >
            <FiSliders /> {adjusting ? 'Hide Ingredients' : 'Adjust Ingredients'}
          </button>
        </div>
      </div>

      {/* Interactive Ingredient Sliders */}
      {adjusting && (
        <div style={{ padding: '14px', borderRadius: '10px', background: 'rgba(15, 23, 42, 0.55)', border: '1px solid var(--glass-border)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
            <span style={{ fontSize: '0.85rem', color: '#cbd5e1', fontWeight: 600 }}>{t.adjustIngredientsLabel}</span>
            <button type="button" onClick={handleReset} style={{ background: 'none', border: 'none', color: '#60a5fa', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '0.8rem' }}>
              <FiRotateCcw /> {t.resetIngredients}
            </button>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(145px, 1fr))', gap: '10px' }}>
            {[
              { label: t.riceLabel, val: riceG, set: setRiceG, max: 600 },
              { label: t.proteinLabel, val: proteinG, set: setProteinG, max: 400 },
              { label: t.oilGheeLabel, val: oilG, set: setOilG, max: 80 },
              { label: t.eggCountLabel, val: eggCnt, set: setEggCnt, max: 6 },
              { label: t.masalaVegLabel, val: otherG, set: setOtherG, max: 300 },
            ].map((ctl) => (
              <label key={ctl.label} style={{ fontSize: '0.78rem', color: '#94a3b8', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <span>{ctl.label}: <strong style={{ color: '#f8fafc' }}>{ctl.val}</strong></span>
                <input
                  type="range"
                  min="0"
                  max={ctl.max}
                  step={ctl.max <= 6 ? 0.5 : 5}
                  value={ctl.val}
                  onChange={(e) => {
                    const nv = parseFloat(e.target.value);
                    ctl.set(nv);
                  }}
                />
              </label>
            ))}
          </div>
        </div>
      )}

      {/* Calorie Headline Tiles */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '12px' }}>
        <div style={{ padding: '12px', borderRadius: '10px', background: 'rgba(245, 158, 11, 0.08)', border: '1px solid rgba(245, 158, 11, 0.25)' }}>
          <span style={{ fontSize: '0.75rem', color: '#94a3b8', display: 'block', textTransform: 'uppercase' }}>{t.calPerServing} ({calculated.serving_weight_g}g)</span>
          <strong data-testid="estimated-serving-calories" style={{ fontSize: '1.5rem', color: '#fbbf24' }}>{Math.round(ps.calories_kcal)} kcal</strong>
        </div>
        <div style={{ padding: '12px', borderRadius: '10px', background: 'rgba(56, 189, 248, 0.08)', border: '1px solid rgba(56, 189, 248, 0.25)' }}>
          <span style={{ fontSize: '0.75rem', color: '#94a3b8', display: 'block', textTransform: 'uppercase' }}>{t.calPer100g}</span>
          <strong style={{ fontSize: '1.5rem', color: '#38bdf8' }}>{Math.round(p100.calories_kcal)} kcal</strong>
        </div>
        <div style={{ padding: '12px', borderRadius: '10px', background: 'rgba(16, 185, 129, 0.08)', border: '1px solid rgba(16, 185, 129, 0.25)' }}>
          <span style={{ fontSize: '0.75rem', color: '#94a3b8', display: 'block', textTransform: 'uppercase' }}>{t.calRange}</span>
          <strong style={{ fontSize: '1.25rem', color: '#34d399' }}>
            {calculated.estimated_calorie_range_kcal.min} – {calculated.estimated_calorie_range_kcal.max} kcal
          </strong>
        </div>
      </div>

      {/* Stacked Macronutrient Caloric Share Bar */}
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: '6px', color: '#cbd5e1' }}>
          <span>Carbs {split.carbohydrates_pct}%</span>
          <span>Protein {split.protein_pct}%</span>
          <span>Fat {split.fat_pct}%</span>
        </div>
        <div style={{ height: '14px', width: '100%', borderRadius: '999px', overflow: 'hidden', display: 'flex', background: 'rgba(255,255,255,0.08)' }}>
          <div style={{ width: `${split.carbohydrates_pct}%`, background: '#38bdf8' }} title={`Carbohydrates ${ps.carbohydrates_g}g`} />
          <div style={{ width: `${split.protein_pct}%`, background: '#10b981' }} title={`Protein ${ps.protein_g}g`} />
          <div style={{ width: `${split.fat_pct}%`, background: '#f59e0b' }} title={`Fat ${ps.fat_g}g`} />
        </div>
      </div>

      {/* Detailed Nutrient Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: '10px', fontSize: '0.86rem' }}>
        {[
          { k: 'Carbohydrates', v: `${ps.carbohydrates_g} g`, c: '#38bdf8' },
          { k: 'Protein', v: `${ps.protein_g} g`, c: '#34d399' },
          { k: 'Total Fat', v: `${ps.fat_g} g`, c: '#fbbf24' },
          { k: 'Saturated Fat', v: `${ps.saturated_fat_g} g`, c: '#fb923c' },
          { k: 'Dietary Fibre', v: `${ps.dietary_fiber_g} g`, c: '#a78bfa' },
          { k: 'Sodium', v: `${ps.sodium_mg} mg`, c: '#f87171' },
        ].map((item) => (
          <div key={item.k} style={{ padding: '10px', borderRadius: '8px', background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.07)' }}>
            <span style={{ display: 'block', fontSize: '0.75rem', color: '#94a3b8' }}>{item.k}</span>
            <strong style={{ color: item.c, fontSize: '1.05rem' }}>{item.v}</strong>
          </div>
        ))}
      </div>

      <p style={{ margin: 0, fontSize: '0.78rem', color: '#94a3b8', lineHeight: 1.5 }}>
        <FiInfo style={{ verticalAlign: 'middle', marginRight: '5px' }} />
        <strong>Assumptions:</strong> {baseEstimate?.assumptions} · {t.nutritionEstimateDisclaimer}
      </p>
    </div>
  );
};

export default NutritionInteractiveCard;
