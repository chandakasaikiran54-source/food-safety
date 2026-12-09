const mongoose = require('mongoose');

const isRestaurantInspection = function () {
    return this.reviewType !== 'scan_review';
};

const inspectionSchema = new mongoose.Schema(
    {
        reviewType: {
            type: String,
            enum: ['restaurant_inspection', 'scan_review'],
            default: 'restaurant_inspection'
        },
        // Scan-review fields (one unique inspection per scanId to avoid duplicates)
        scanId: {
            type: mongoose.Schema.Types.ObjectId,
            ref: 'Scan',
            unique: true,
            sparse: true
        },
        customerUserId: {
            type: mongoose.Schema.Types.ObjectId,
            ref: 'User',
            default: null
        },
        dishName: {
            type: String,
            default: null
        },
        scanDate: {
            type: Date,
            default: null
        },
        reviewQueueStatus: {
            type: String,
            enum: ['Pending Review', 'In Review', 'Completed'],
            default: 'Pending Review'
        },
        reasons: {
            type: [String],
            default: []
        },
        complaintIds: [{
            type: mongoose.Schema.Types.ObjectId,
            ref: 'Complaint'
        }],
        complaintCount: {
            type: Number,
            default: 0
        },
        inspectorOfficerId: {
            type: String,
            default: null
        },
        inspectorUserId: {
            type: mongoose.Schema.Types.ObjectId,
            ref: 'User',
            default: null
        },
        inspectionMode: {
            type: String,
            enum: ['Photo review', 'On-site inspection', null],
            default: null
        },
        finding: {
            type: String,
            default: null
        },
        supportingObservation: {
            type: String,
            default: null
        },
        followUpAction: {
            type: String,
            default: null
        },
        internalNotes: {
            type: String,
            default: null
        },
        flaggedForOnSite: {
            type: Boolean,
            default: false
        },
        linkedLabResultId: {
            type: mongoose.Schema.Types.ObjectId,
            ref: 'LabResult',
            default: null
        },
        startedAt: {
            type: Date,
            default: null
        },
        reviewedAt: {
            type: Date,
            default: null
        },

        // Legacy Restaurant Inspection fields (required only when reviewType === 'restaurant_inspection')
        restaurantId: {
            type: mongoose.Schema.Types.ObjectId,
            required: isRestaurantInspection,
            ref: 'Restaurant'
        },
        officerId: {
            type: mongoose.Schema.Types.ObjectId,
            required: isRestaurantInspection,
            ref: 'User'
        },
        date: {
            type: Date,
            required: isRestaurantInspection
        },
        foodStatus: {
            type: String,
            required: isRestaurantInspection
        },
        hygieneRating: {
            type: Number,
            required: isRestaurantInspection
        },
        rawMaterialStatus: {
            type: String,
            required: isRestaurantInspection
        },
        kitchenCleanliness: {
            type: String,
            required: isRestaurantInspection
        },
        overallRating: {
            type: Number,
            required: isRestaurantInspection
        },
        remarks: {
            type: String
        },
        nextInspectionDate: {
            type: Date
        },
        foodStorageCondition: {
            type: String,
            required: isRestaurantInspection
        },
        wasteManagement: {
            type: String,
            required: isRestaurantInspection
        },
        pestControl: {
            type: String,
            required: isRestaurantInspection
        },
        staffHygiene: {
            type: String,
            required: isRestaurantInspection
        }
    },
    {
        timestamps: true
    }
);

module.exports = mongoose.model('Inspection', inspectionSchema);
