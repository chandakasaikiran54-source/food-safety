const Scan = require('../models/Scan');
const {
    extractAiReviewReasons,
    ensureScanReviewInspection,
    serializeCustomerScanWithReview,
    serializeCustomerScansWithReviews,
} = require('../utils/scanReviewHelper');
const axios = require('axios');
const path = require('path');
const fs = require('fs');
const FormData = require('form-data');

const generateHowToEatGuide = (mealItems) => {
    let guide = [];
    let suggestion = "These items can be eaten in any preferred order.";
    
    if (!mealItems || mealItems.length === 0) return { guide, suggestion };

    const itemNames = mealItems.map(item => item.name.toLowerCase());
    
    const hasBiryani = itemNames.includes("chicken biryani") || itemNames.includes("biryani");
    const hasRaita = itemNames.includes("raita");
    const hasSalad = itemNames.includes("onion salad") || itemNames.includes("salad");
    const hasLemon = itemNames.includes("lemon");
    
    const hasDosa = itemNames.includes("dosa");
    const hasSambar = itemNames.includes("sambar");
    const hasChutney = itemNames.includes("coconut chutney") || itemNames.includes("chutney");

    // Generate Rules for Biryani Meal
    if (hasBiryani) {
        let biryaniRule = "Main dish. Eat directly";
        if (hasRaita) biryaniRule += " or combine with the detected raita.";
        else biryaniRule += ".";
        guide.push({ item: "Chicken Biryani", instructions: biryaniRule });
        
        if (hasRaita) guide.push({ item: "Raita", instructions: "Usually eaten as a side with biryani. You can mix a small amount with biryani or eat it separately." });
        if (hasSalad) guide.push({ item: "Onion Salad", instructions: "Can be eaten separately as a side." });
        if (hasLemon) guide.push({ item: "Lemon", instructions: "Optional. Add according to personal taste." });
        
        suggestion = "These items are commonly eaten together. You can combine the biryani with raita and have the salad/lemon separately according to your preference.";
    } 
    // Generate Rules for Dosa Meal
    else if (hasDosa) {
        guide.push({ item: "Dosa", instructions: "Main dish. Can commonly be eaten with the detected sambar and chutney." });
        if (hasSambar) guide.push({ item: "Sambar", instructions: "Can be combined with dosa." });
        if (hasChutney) guide.push({ item: "Coconut Chutney", instructions: "Can be eaten as a side/dip." });
        
        let sugText = "Dosa can commonly be eaten with";
        if (hasSambar && hasChutney) sugText += " the detected sambar and coconut chutney.";
        else if (hasSambar) sugText += " the detected sambar.";
        else if (hasChutney) sugText += " the detected chutney.";
        else sugText = "Dosa can be eaten directly.";
        
        suggestion = sugText;
    }
    // Generic
    else {
        mealItems.forEach(item => {
            if (item.name !== "Unknown Food Item") {
                guide.push({ item: item.name, instructions: "Can be eaten according to personal preference." });
            }
        });
    }

    return { guide, suggestion };
};

const inFlightScans = new Set();

const cleanupTempUpload = (file) => {
    if (file && file.path) {
        fs.unlink(path.resolve(file.path), () => {});
    }
};

const classifyAiError = (error) => {
    if (error.code === 'ECONNABORTED' || /timeout/i.test(error.message || '')) {
        return {
            status: 504,
            code: 'AI_TIMEOUT',
            message: 'AI analysis timed out. Please try again with a smaller or clearer food photo.',
        };
    }

    if (error.response) {
        const aiStatus = error.response.status;
        const aiMsg = error.response.data?.message;
        if (aiStatus === 400) {
            return {
                status: 400,
                code: error.response.data?.status || 'INVALID_IMAGE',
                message: aiMsg || 'Invalid food image uploaded. Please use a valid JPG, JPEG, or PNG image.',
            };
        }
        if (aiStatus === 405) {
            return {
                status: 502,
                code: 'AI_METHOD_NOT_ALLOWED',
                message: 'AI service rejected the /analyze request method (HTTP 405). Check AI route configuration.',
            };
        }
        if (aiStatus === 404) {
            return {
                status: 502,
                code: 'AI_ENDPOINT_NOT_FOUND',
                message: 'AI /analyze endpoint was not found (HTTP 404). Verify AI_SERVICE_URL configuration.',
            };
        }
        if (aiStatus === 503) {
            return {
                status: 503,
                code: error.response.data?.status || 'AI_SERVICE_UNAVAILABLE',
                message: aiMsg || 'AI model service is currently unavailable (HTTP 503).',
            };
        }
        if (aiStatus >= 500) {
            return {
                status: 502,
                code: 'AI_INTERNAL_ERROR',
                message: aiMsg || `AI service encountered an error during analysis (HTTP ${aiStatus}).`,
            };
        }
        return {
            status: 502,
            code: 'AI_BAD_RESPONSE',
            message: aiMsg || `Unexpected AI service response (HTTP ${aiStatus}).`,
        };
    }

    return {
        status: 503,
        code: 'AI_CONNECTION_FAILED',
        message: 'Unable to connect to the AI analysis service. Please verify the AI service is running and try again.',
    };
};

exports.analyzeFood = async (req, res, next) => {
    const userKey = req.user?._id ? String(req.user._id) : 'anonymous';
    if (inFlightScans.has(userKey)) {
        cleanupTempUpload(req.file);
        return res.status(429).json({
            success: false,
            status: 'DUPLICATE_REQUEST',
            message: 'An image analysis request is already in progress. Please wait for it to complete.',
        });
    }

    inFlightScans.add(userKey);
    try {
        if (!req.file) {
            return res.status(400).json({ success: false, message: 'Please upload a valid JPG, JPEG, or PNG image.' });
        }

        if (req.file.size === 0 || (req.file.buffer && req.file.buffer.length === 0)) {
            cleanupTempUpload(req.file);
            return res.status(400).json({ success: false, message: 'Uploaded image file is empty. Please choose a valid image.' });
        }

        const aiServiceUrl = process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000/analyze';
        const isLoopbackAi = /^https?:\/\/(127\.0\.0\.1|localhost)(:|\/|$)/i.test(aiServiceUrl);
        const uploadName = req.file.originalname || req.file.filename || 'food-upload.jpg';

        console.log(`[AI] Sending image to AI service: ${aiServiceUrl}`);

        const formData = new FormData();
        if (req.file.buffer) {
            formData.append('image', req.file.buffer, {
                filename: uploadName,
                contentType: req.file.mimetype || 'image/jpeg',
            });
        } else {
            const absolutePath = path.resolve(req.file.path);
            formData.append('image', fs.createReadStream(absolutePath), uploadName);
        }
        formData.append('filename', uploadName);
        if (req.body && req.body.serving_weight_g) {
            formData.append('serving_weight_g', String(req.body.serving_weight_g));
        }
        if (req.body && req.body.mm_per_px) {
            formData.append('mm_per_px', String(req.body.mm_per_px));
        }

        let aiResult = {};
        try {
            const response = await axios.post(aiServiceUrl, formData, {
                headers: formData.getHeaders(),
                timeout: 25000,
                ...(isLoopbackAi ? { proxy: false } : {}),
            });
            console.log(`[AI] AI service response: ${response.status}`);
            aiResult = response.data;
        } catch (error) {
            cleanupTempUpload(req.file);
            const mapped = classifyAiError(error);
            console.error(`[AI] Request failed (${mapped.code} -> HTTP ${mapped.status}): ${error.message}`);
            return res.status(mapped.status).json({
                success: false,
                status: mapped.code,
                message: mapped.message,
            });
        }

        cleanupTempUpload(req.file);
        const persistedImage = aiResult.thumbnail || (req.file.filename ? `/uploads/${req.file.filename}` : 'inline://analyzed-dish');

        // Save to Database
        let scanData = {
            userId: req.user._id,
            image: persistedImage,
            isFood: aiResult.isFood !== false
        };

        if (aiResult.isFood === false) {
            const data = aiResult.data || {};
            const rejectedStatus = data.status || aiResult.status || 'NOT_FOOD';
            const fallbackMsg = (rejectedStatus === 'UNCERTAIN' || rejectedStatus === 'LOW_IMAGE_QUALITY')
                ? 'Unable to identify food clearly. Please retake the photo.'
                : 'No food detected. Please upload a clear food image.';
            scanData.isFood = false;
            scanData.status = rejectedStatus;
            scanData.reasonCode = data.reasonCode || aiResult.reasonCode || rejectedStatus;
            scanData.message = data.message || aiResult.message || fallbackMsg;
            scanData.visualAssessmentStatus = rejectedStatus;
            scanData.score = null;
            scanData.qualityScore = null;
            scanData.defectScore = null;
            scanData.hygieneStatus = 'NOT_APPLICABLE';
            scanData.cookingStatus = 'NOT_APPLICABLE';
            scanData.detectedFood = null;
            scanData.category = null;
            scanData.confidence = data.confidence !== undefined ? data.confidence : 0.0;
            scanData.hygieneConfidence = null;
            scanData.microbialSafetyRisk = 'NOT_APPLICABLE';
            scanData.visibleIssues = [];
            scanData.irregularities = [];
            scanData.positiveIndicators = [];
            scanData.howToEat = [];
            scanData.stage1 = aiResult.stage1 || null;
            scanData.stage2 = null;
            scanData.opticalQuality = data.opticalQuality || null;
            scanData.riceAnalysisEligible = false;
            scanData.riceAnalysis = null;
            scanData.riceChickenVisualCheck = null;
            scanData.qualityDisplayMode = 'UNAVAILABLE';
            scanData.modelInfo = data.model_info || aiResult.model_info || null;
            scanData.modelVersion = data.model_info?.architecture || 'MobileNetV2';
        } else {
            const data = aiResult.data || {};
            scanData.isFood = true;
            scanData.status = data.status || aiResult.status || 'CLASSIFIED';
            scanData.reasonCode = 'FOOD_CONFIRMED';
            scanData.detectedFood = data.foodName || 'Food Item';
            scanData.category = data.foodCategory || data.foodName || 'Food';
            scanData.confidence = data.foodConfidence || 0.0;
            scanData.modelInfo = data.model_info || aiResult.model_info || null;
            scanData.modelVersion = data.model_info?.architecture || 'MobileNetV2';
            scanData.stage1 = aiResult.stage1 || null;
            scanData.stage2 = aiResult.stage2 || null;
            scanData.opticalQuality = data.opticalQuality || null;
            scanData.riceAnalysisEligible = Boolean(aiResult.riceAnalysisEligible || data.riceAnalysis?.applicable);
            scanData.riceAnalysis = data.riceAnalysis || null;
            scanData.riceChickenVisualCheck = data.riceChickenVisualCheck || null;
            scanData.hygieneNote = data.hygieneNote || 'A photo cannot verify hygiene or detect bacteria.';
            scanData.biryaniVariant = data.biryaniVariant || null;
            scanData.regionalBiryani = data.regionalBiryani || null;
            scanData.biryaniSuitability = data.biryaniSuitability || null;
            scanData.nutritionEstimate = data.nutritionEstimate || null;
            scanData.chickenAppearance = data.chickenAppearance || null;
            scanData.advantagesDisadvantages = data.advantagesDisadvantages || null;
            scanData.analysisStages = data.analysisStages || null;
            
            // Visual Quality Fields (never substitute dish-classification confidence)
            const aiVisQual = typeof data.qualityScore === 'number' && Number.isFinite(data.qualityScore) ? data.qualityScore : null;
            scanData.qualityScore = aiVisQual;
            scanData.score = aiVisQual;
            scanData.finalQualityScore = null;
            scanData.userFeedbackScore = null;
            scanData.qualityDisplayMode = aiVisQual !== null ? 'VISUAL_ASSESSMENT_ONLY' : 'UNAVAILABLE';
            scanData.assessmentDifference = aiVisQual !== null ? 'Visual assessment only' : 'Validated AI visual quality score unavailable.';
            scanData.defectScore = data.defectScore !== undefined ? data.defectScore : null;
            scanData.qualityLevel = data.qualityLevel || 'DISH_RECOGNITION_ONLY';
            scanData.reason = data.reason || aiResult.message || '';
            scanData.message = data.reason || aiResult.message || '';
            scanData.visualAssessmentStatus = data.visualAssessmentStatus || 'DISH_CLASSIFIED';
            scanData.microbialSafetyRisk = 'RGB_CANNOT_CONFIRM_SAFETY';
            scanData.hygieneConfidence = null; // Food category confidence is NEVER reused as a hygiene score
            scanData.visibleIssues = data.visibleIssues || [];
            scanData.irregularities = data.irregularities || [];
            scanData.positiveIndicators = data.positiveIndicators || [];
            scanData.howToEat = data.howToEat || [];
            
            scanData.limitations = data.limitations || "This AI performs two-stage food detection and dish classification. It cannot directly detect bacteria, viruses, toxins, pesticides, or other microscopic/chemical contaminants. Visual appearance does not guarantee microbiological safety.";
        }

        const scan = await Scan.create(scanData);

        if (scan.isFood !== false) {
            const aiReview = extractAiReviewReasons(scan);
            if (aiReview.shouldQueue) {
                await ensureScanReviewInspection({
                    scan,
                    reasons: aiReview.reasons,
                    flaggedForOnSite: aiReview.flaggedForOnSite,
                });
            }
        }

        const serializedScan = await serializeCustomerScanWithReview(scan);

        res.status(201).json({
            success: true,
            data: serializedScan
        });
    } catch (error) {
        console.error(error);
        next(error);
    } finally {
        inFlightScans.delete(userKey);
    }
};

exports.getScans = async (req, res, next) => {
    try {
        const scans = await Scan.find({ userId: req.user._id }).sort({ createdAt: -1 });
        const serializedScans = await serializeCustomerScansWithReviews(scans);
        res.json({ success: true, data: serializedScans });
    } catch (error) {
        next(error);
    }
};

exports.getScanById = async (req, res, next) => {
    try {
        const scan = await Scan.findOne({ _id: req.params.id, userId: req.user._id });
        if (!scan) {
            return res.status(404).json({ success: false, message: 'Scan not found' });
        }
        const serializedScan = await serializeCustomerScanWithReview(scan);
        res.json({ success: true, data: serializedScan });
    } catch (error) {
        next(error);
    }
};

exports.deleteScan = async (req, res, next) => {
    try {
        const scan = await Scan.findOne({ _id: req.params.id, userId: req.user._id });
        if (!scan) {
            return res.status(404).json({ success: false, message: 'Scan not found' });
        }
        await Scan.deleteOne({ _id: req.params.id, userId: req.user._id });
        res.json({ success: true, message: 'Scan removed' });
    } catch (error) {
        next(error);
    }
};

const parseOptionalStar = (raw) => {
    if (raw === null || raw === undefined || raw === '') return null;
    const n = Number(raw);
    if (!Number.isInteger(n) || n < 1 || n > 5) {
        return NaN;
    }
    return n;
};

const computeCombinedQualityScore = ({ aiVisualQuality, tasteRating, overallQualityRating }) => {
    const ratings = [tasteRating, overallQualityRating].filter((v) => typeof v === 'number' && Number.isInteger(v));
    const aiQual = typeof aiVisualQuality === 'number' && Number.isFinite(aiVisualQuality) ? aiVisualQuality : null;

    if (ratings.length === 0) {
        return {
            tasteRating: null,
            overallQualityRating: null,
            userFeedbackScore: null,
            finalQualityScore: null,
            qualityDisplayMode: aiQual !== null ? 'VISUAL_ASSESSMENT_ONLY' : 'UNAVAILABLE',
            assessmentDifference: 'Visual assessment only',
        };
    }

    const avgRating = ratings.reduce((acc, r) => acc + r, 0) / ratings.length;
    const userScore = ((avgRating - 1) / 4) * 100;

    if (aiQual === null) {
        return {
            tasteRating,
            overallQualityRating,
            userFeedbackScore: Math.round(userScore),
            finalQualityScore: null,
            qualityDisplayMode: 'USER_RATINGS_ONLY',
            assessmentDifference: 'Validated AI visual quality score unavailable; user ratings stored separately without combining with dish confidence.',
        };
    }

    const combined = Math.round((0.70 * aiQual) + (0.30 * userScore));
    const diff = Math.abs(aiQual - userScore);
    const assessmentDifference = diff > 20
        ? 'Visual appearance and user ratings differ; visual quality does not capture taste, aroma, or internal condition.'
        : 'AI visual quality and user ratings are generally aligned.';

    return {
        tasteRating,
        overallQualityRating,
        userFeedbackScore: Math.round(userScore),
        finalQualityScore: combined,
        qualityDisplayMode: 'COMBINED',
        assessmentDifference,
    };
};

exports.computeCombinedQualityScore = computeCombinedQualityScore;

exports.submitCustomerAssessment = async (req, res, next) => {
    try {
        const body = req.body || {};
        const scanId = req.params.id;

        const scan = await Scan.findOne({ _id: scanId, userId: req.user._id });
        if (!scan) {
            return res.status(404).json({ success: false, message: 'Scan not found' });
        }
        if (scan.isFood === false || ['NOT_FOOD', 'UNCERTAIN', 'LOW_IMAGE_QUALITY'].includes(scan.visualAssessmentStatus)) {
            return res.status(400).json({
                success: false,
                message: 'Feedback is unavailable for rejected non-food or unclear images.'
            });
        }

        const rawTaste = body.tasteRating !== undefined ? body.tasteRating : body.taste;
        const rawOverall = body.overallQualityRating !== undefined
            ? body.overallQualityRating
            : (body.qualityRating !== undefined ? body.qualityRating : body.quality);

        const tasteRating = parseOptionalStar(rawTaste);
        const overallQualityRating = parseOptionalStar(rawOverall);
        if (Number.isNaN(tasteRating) || Number.isNaN(overallQualityRating)) {
            return res.status(400).json({
                success: false,
                message: 'Ratings must be whole stars from 1 to 5 (or skipped).'
            });
        }

        // Only update feedback & combined quality score; preserve existing image/rice/chicken/hygiene analysis untouched
        const calc = computeCombinedQualityScore({
            aiVisualQuality: typeof scan.qualityScore === 'number' && Number.isFinite(scan.qualityScore) ? scan.qualityScore : null,
            tasteRating,
            overallQualityRating,
        });

        scan.customerAssessment = {
            tasteRating: calc.tasteRating,
            overallQualityRating: calc.overallQualityRating,
            quality: null,
            taste: null,
            comment: null,
        };
        scan.userFeedbackScore = calc.userFeedbackScore;
        scan.finalQualityScore = calc.finalQualityScore;
        scan.qualityDisplayMode = calc.qualityDisplayMode;
        scan.assessmentDifference = calc.assessmentDifference;
        scan.score = calc.finalQualityScore !== null
            ? calc.finalQualityScore
            : (typeof scan.qualityScore === 'number' && Number.isFinite(scan.qualityScore) ? scan.qualityScore : null);

        await scan.save();
        const serializedScan = await serializeCustomerScanWithReview(scan);

        res.status(200).json({
            success: true,
            data: serializedScan
        });
    } catch (error) {
        console.error(error);
        next(error);
    }
};
