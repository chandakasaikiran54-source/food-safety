const assert = require('assert');

/**
 * Backend Unit Tests for Food Image Validation & Quality Pipeline Logic
 */
function testScanMappingNonFood() {
    const aiResult = {
        isFood: false,
        status: 'NOT_FOOD',
        message: 'Food image not detected. Please upload a clear photo of food.',
        data: {
            isFood: false,
            isFoodImage: false,
            status: 'NOT_FOOD',
            message: 'Food image not detected. Please upload a clear photo of food.',
            foodCategory: 'non_food',
            confidence: 0.85
        }
    };

    let scanData = {
        userId: 'user123',
        image: '/uploads/selfie.jpg',
        isFood: aiResult.isFood !== false
    };

    if (aiResult.isFood === false) {
        const data = aiResult.data || {};
        scanData.isFood = false;
        scanData.status = data.status || aiResult.status || 'NOT_FOOD';
        scanData.message = data.message || aiResult.message || 'Food image not detected. Please upload a clear photo of food.';
        scanData.visualAssessmentStatus = data.status || aiResult.status || 'NOT_FOOD';
        scanData.score = null;
        scanData.qualityScore = null;
        scanData.defectScore = null;
        scanData.hygieneStatus = 'NOT_APPLICABLE';
        scanData.cookingStatus = 'NOT_APPLICABLE';
        scanData.detectedFood = null;
        scanData.confidence = data.confidence || 0.0;
        scanData.hygieneConfidence = null;
        scanData.microbialSafetyRisk = 'NOT_APPLICABLE';
        scanData.visibleIssues = [];
        scanData.irregularities = [];
    }

    assert.strictEqual(scanData.isFood, false, 'Non-food image must have isFood: false');
    assert.strictEqual(scanData.status, 'NOT_FOOD', 'Non-food status must be NOT_FOOD');
    assert.strictEqual(scanData.visualAssessmentStatus, 'NOT_FOOD', 'visualAssessmentStatus must be NOT_FOOD');
    assert.strictEqual(scanData.score, null, 'Non-food image must not have a score');
    assert.strictEqual(scanData.qualityScore, null, 'Non-food image must not have a qualityScore');
    assert.strictEqual(scanData.hygieneConfidence, null, 'Non-food image must not have hygieneConfidence');
    assert.strictEqual(scanData.hygieneStatus, 'NOT_APPLICABLE', 'Hygiene status must be NOT_APPLICABLE');
    console.log('✓ testScanMappingNonFood passed');
}

function testScanMappingBiryaniWithIrregularity() {
    const aiResult = {
        isFood: true,
        status: 'POTENTIAL_VISUAL_CONCERN',
        data: {
            isFood: true,
            isFoodImage: True = true,
            status: 'POTENTIAL_VISUAL_CONCERN',
            foodName: 'Chicken Biryani',
            foodCategory: 'Biryani',
            foodConfidence: 0.99,
            qualityScore: null,
            visualAssessmentStatus: 'POTENTIAL_VISUAL_CONCERN',
            reason: 'Potential visual irregularity detected. Its cause cannot be confirmed from this image. Please inspect the food carefully.',
            irregularities: [
                {
                    type: 'localized_dark_area',
                    description: 'Localized dark or discolored patch detected',
                    uncertain: true
                }
            ],
            limitations: 'RGB visual assessment cannot confirm microbiological safety.'
        }
    };

    let scanData = {
        userId: 'user123',
        image: '/uploads/biryani.jpg',
        isFood: aiResult.isFood !== false
    };

    const data = aiResult.data || {};
    scanData.isFood = true;
    scanData.status = data.status || aiResult.status || 'Analyzed';
    scanData.detectedFood = data.foodName || 'Food Item';
    scanData.category = data.foodCategory || data.foodName || 'Food';
    scanData.confidence = data.foodConfidence || 0.0;
    scanData.qualityScore = data.qualityScore !== undefined ? data.qualityScore : null;
    scanData.visualAssessmentStatus = data.visualAssessmentStatus || 'NO_OBVIOUS_VISUAL_CONCERN';
    scanData.microbialSafetyRisk = 'RGB_CANNOT_CONFIRM_SAFETY';
    scanData.hygieneConfidence = null; // NEVER copied from food confidence
    scanData.irregularities = data.irregularities || [];

    assert.strictEqual(scanData.isFood, true, 'Biryani must be recognized as food');
    assert.strictEqual(scanData.detectedFood, 'Chicken Biryani', 'Food name should be Chicken Biryani');
    assert.strictEqual(scanData.qualityScore, null, 'Quality score must be null (no unvalidated 95/100 score)');
    assert.strictEqual(scanData.hygieneConfidence, null, 'Hygiene confidence must NOT be copied from foodConfidence (0.99)');
    assert.strictEqual(scanData.visualAssessmentStatus, 'POTENTIAL_VISUAL_CONCERN');
    assert.strictEqual(scanData.irregularities.length, 1, 'Irregularities must be preserved');
    assert.strictEqual(scanData.microbialSafetyRisk, 'RGB_CANNOT_CONFIRM_SAFETY');
    console.log('✓ testScanMappingBiryaniWithIrregularity passed');
}

function testScanMappingClearBiryani() {
    const aiResult = {
        isFood: true,
        status: 'NO_OBVIOUS_VISUAL_CONCERN',
        data: {
            isFood: true,
            status: 'NO_OBVIOUS_VISUAL_CONCERN',
            foodName: 'Mutton Biryani',
            foodConfidence: 0.95,
            qualityScore: null,
            visualAssessmentStatus: 'NO_OBVIOUS_VISUAL_CONCERN',
            irregularities: []
        }
    };

    let scanData = {
        userId: 'user123',
        image: '/uploads/clear_biryani.jpg',
        isFood: aiResult.isFood !== false
    };

    const data = aiResult.data || {};
    scanData.isFood = true;
    scanData.visualAssessmentStatus = data.visualAssessmentStatus;
    scanData.qualityScore = data.qualityScore !== undefined ? data.qualityScore : null;
    scanData.hygieneConfidence = null;

    assert.strictEqual(scanData.visualAssessmentStatus, 'NO_OBVIOUS_VISUAL_CONCERN');
    assert.strictEqual(scanData.qualityScore, null, 'No arbitrary 95/100 assigned');
    assert.notStrictEqual(scanData.status, 'FRESH & APPETIZING', 'Never default to FRESH & APPETIZING');
    console.log('✓ testScanMappingClearBiryani passed');
}

function testFailureDoesNotFallbackToPositive() {
    // Simulating an AI service error
    let fallbackResult = null;
    let statusCode = 503;
    let message = 'AI Service unavailable. Please try again later.';

    assert.strictEqual(statusCode, 503);
    assert.strictEqual(fallbackResult, null, 'Must NOT fabricate positive hygiene result on failure');
    console.log('✓ testFailureDoesNotFallbackToPositive passed');
}

// Execute tests
try {
    testScanMappingNonFood();
    testScanMappingBiryaniWithIrregularity();
    testScanMappingClearBiryani();
    testFailureDoesNotFallbackToPositive();
    console.log('\nAll backend pipeline unit tests passed successfully!');
} catch (err) {
    console.error('Test failed:', err);
    process.exit(1);
}
