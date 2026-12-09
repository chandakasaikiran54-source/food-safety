const mongoose = require('mongoose');

const scanSchema = new mongoose.Schema({
    userId: {
        type: mongoose.Schema.Types.ObjectId,
        required: true,
        ref: 'User'
    },
    image: {
        type: String,
        required: true
    },
    isFood: {
        type: Boolean,
        default: true
    },
    status: {
        type: String
    },
    message: {
        type: String
    },
    detectedFood: {
        type: String
    },
    category: {
        type: String
    },
    confidence: {
        type: Number
    },
    score: {
        type: Number
    },
    freshness: {
        type: String
    },
    visibleMold: {
        type: String
    },
    visibleDiscoloration: {
        type: String
    },
    visibleContamination: {
        type: String
    },
    visualHygieneRisk: {
        type: String
    },
    visualAssessmentStatus: {
        type: String
    },
    hygieneConfidence: {
        type: Number
    },
    visibleIssues: {
        type: [String],
        default: []
    },
    irregularities: {
        type: [mongoose.Schema.Types.Mixed],
        default: []
    },
    cookingStatus: {
        type: String
    },
    cookingConfidence: {
        type: Number
    },
    visibleCookingIndicators: {
        type: [String],
        default: []
    },
    analysisType: {
        type: String,
        default: 'RGB'
    },
    reconstructedSpectralReference: {
        type: String
    },
    measuredSpectralReference: {
        type: String
    },
    sensorResults: {
        type: mongoose.Schema.Types.Mixed
    },
    multimodalResult: {
        type: String
    },
    modelVersion: {
        type: String,
        default: 'MobileNetV3-Food-v1'
    },
    modelInfo: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    reasonCode: {
        type: String
    },
    stage1: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    stage2: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    opticalQuality: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    riceAnalysisEligible: {
        type: Boolean,
        default: false
    },
    riceAnalysis: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    riceChickenVisualCheck: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    inspectionId: {
        type: mongoose.Schema.Types.ObjectId,
        ref: 'Inspection',
        default: null
    },
    inspectorReviewStatus: {
        type: String,
        default: null
    },
    hygieneNote: {
        type: String,
        default: 'A photo cannot verify hygiene or detect bacteria.'
    },
    biryaniVariant: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    regionalBiryani: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    biryaniSuitability: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    nutritionEstimate: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    chickenAppearance: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    advantagesDisadvantages: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    analysisStages: {
        type: mongoose.Schema.Types.Mixed,
        default: null
    },
    positiveIndicators: {
        type: [String],
        default: []
    },

    recommendations: {
        type: [String],
        default: []
    },
    limitations: {
        type: String
    },
    mealItems: {
        type: [mongoose.Schema.Types.Mixed],
        default: []
    },
    howToEatGuide: {
        type: [mongoose.Schema.Types.Mixed],
        default: []
    },
    mealSuggestion: {
        type: String
    },
    // Food Quality Assessment Fields
    qualityScore: {
        type: Number
    },
    defectScore: {
        type: Number
    },
    microbialSafetyRisk: {
        type: String
    },
    qualityLevel: {
        type: String
    },
    reason: {
        type: String
    },
    customerAssessment: {
        tasteRating: { type: Number, min: 1, max: 5, default: null },
        overallQualityRating: { type: Number, min: 1, max: 5, default: null },
        quality: { type: String, default: null },
        taste: { type: String, default: null },
        comment: { type: String, default: null }
    },
    userFeedbackScore: {
        type: Number,
        default: null
    },
    qualityDisplayMode: {
        type: String,
        default: 'VISUAL_ASSESSMENT_ONLY'
    },
    finalQualityScore: {
        type: Number
    },
    assessmentDifference: {
        type: String
    },
    howToEat: {
        type: [String],
        default: []
    }
}, { timestamps: true });

module.exports = mongoose.model('Scan', scanSchema);
