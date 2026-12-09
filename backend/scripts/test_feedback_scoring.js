const assert = require('assert');
const path = require('path');

const scanController = require(path.resolve(__dirname, '../controllers/scanController'));
const Scan = require(path.resolve(__dirname, '../models/Scan'));

function mockRes() {
  return {
    statusCode: 200,
    body: null,
    status(c) { this.statusCode = c; return this; },
    json(p) { this.body = p; return this; },
  };
}

async function run() {
  const { computeCombinedQualityScore, submitCustomerAssessment } = scanController;

  // 1. Exact prompt example: AI visual quality 80/100, Taste 4/5, Overall quality 2/5 -> 71/100
  const ex = computeCombinedQualityScore({
    aiVisualQuality: 80,
    tasteRating: 4,
    overallQualityRating: 2,
  });
  assert.strictEqual(ex.userFeedbackScore, 50);
  assert.strictEqual(ex.finalQualityScore, 71, 'Prompt test example (80, 4, 2) must equal 71/100');
  assert.strictEqual(ex.qualityDisplayMode, 'COMBINED');

  // 2. Single rating when one question is skipped
  const oneSkipped = computeCombinedQualityScore({
    aiVisualQuality: 80,
    tasteRating: 5,
    overallQualityRating: null,
  });
  assert.strictEqual(oneSkipped.userFeedbackScore, 100);
  assert.strictEqual(oneSkipped.finalQualityScore, 86);

  // 3. Both ratings skipped -> "Visual assessment only"
  const bothSkipped = computeCombinedQualityScore({
    aiVisualQuality: 80,
    tasteRating: null,
    overallQualityRating: null,
  });
  assert.strictEqual(bothSkipped.finalQualityScore, null);
  assert.strictEqual(bothSkipped.qualityDisplayMode, 'VISUAL_ASSESSMENT_ONLY');
  assert.strictEqual(bothSkipped.assessmentDifference, 'Visual assessment only');

  // 4. Validated AI quality unavailable -> omit combined number even if user rated stars
  const noAi = computeCombinedQualityScore({
    aiVisualQuality: null,
    tasteRating: 5,
    overallQualityRating: 4,
  });
  assert.strictEqual(noAi.finalQualityScore, null);
  assert.strictEqual(noAi.qualityDisplayMode, 'USER_RATINGS_ONLY');

  // 5. Changing both ratings from 1 to 5 on the SAME saved Scan increases score by exact 30 points
  // while leaving image, rice, chicken, and hygiene notes untouched
  const origFindOne = Scan.findOne;
  const mockScan = {
    _id: 'scan_test_1',
    userId: 'user_test_1',
    isFood: true,
    visualAssessmentStatus: 'DISH_CLASSIFIED',
    detectedFood: 'Biryani',
    confidence: 0.99,
    qualityScore: 81,
    hygieneNote: 'A photo cannot verify hygiene or detect bacteria.',
    riceChickenVisualCheck: {
      sectionTitle: 'Rice and chicken visual check',
      note: 'A photo cannot verify hygiene or detect bacteria.',
      rice: { visible: true, status: 'No obvious visible concern in this photo', observation: 'Moderate separation.' },
      chicken: { visible: true, status: 'No obvious visible concern in this photo', observation: 'Golden-brown surface.' },
    },
    riceAnalysis: { applicable: true, rice: { type: 'basmati' } },
    chickenAppearance: { chicken_detected: true, summary: 'Golden-brown surface.' },
    customerAssessment: { tasteRating: null, overallQualityRating: null },
    saveCount: 0,
    async save() {
      this.saveCount += 1;
      return this;
    },
  };
  const beforeVisualSnapshot = JSON.stringify({
    riceChickenVisualCheck: mockScan.riceChickenVisualCheck,
    riceAnalysis: mockScan.riceAnalysis,
    chickenAppearance: mockScan.chickenAppearance,
    hygieneNote: mockScan.hygieneNote,
  });

  Scan.findOne = async () => mockScan;
  try {
    const res1 = mockRes();
    await submitCustomerAssessment(
      { user: { _id: 'user_test_1' }, params: { id: 'scan_test_1' }, body: { tasteRating: 1, overallQualityRating: 1 } },
      res1,
      (e) => { throw e; }
    );
    assert.strictEqual(res1.statusCode, 200);
    const scoreAt1 = res1.body.data.finalQualityScore;

    const res5 = mockRes();
    await submitCustomerAssessment(
      { user: { _id: 'user_test_1' }, params: { id: 'scan_test_1' }, body: { tasteRating: 5, overallQualityRating: 5 } },
      res5,
      (e) => { throw e; }
    );
    assert.strictEqual(res5.statusCode, 200);
    const scoreAt5 = res5.body.data.finalQualityScore;

    assert.strictEqual(scoreAt5 - scoreAt1, 30, `Expected 1->5 delta of 30, got ${scoreAt5} - ${scoreAt1}`);
    assert.strictEqual(mockScan.saveCount, 2);

    const afterVisualSnapshot = JSON.stringify({
      riceChickenVisualCheck: res5.body.data.riceChickenVisualCheck,
      riceAnalysis: res5.body.data.riceAnalysis,
      chickenAppearance: res5.body.data.chickenAppearance,
      hygieneNote: res5.body.data.hygieneNote,
    });
    assert.strictEqual(afterVisualSnapshot, beforeVisualSnapshot, 'Feedback updates must never alter visual/hygiene fields');

    // Out-of-range rating rejected with HTTP 400
    const badRes = mockRes();
    await submitCustomerAssessment(
      { user: { _id: 'user_test_1' }, params: { id: 'scan_test_1' }, body: { tasteRating: 6, overallQualityRating: 2 } },
      badRes,
      (e) => { throw e; }
    );
    assert.strictEqual(badRes.statusCode, 400);
  } finally {
    Scan.findOne = origFindOne;
  }

  console.log('ALL FEEDBACK QUALITY SCORING TESTS PASSED (including 80+4★/2★=71 & 1★->5★ delta=30)!');
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
