// Trimmed copies of artifacts/reservation_management/v1.0.0/{evaluation,training}.json and per-language metrics.json.
export const trainingRecord = {
  "model_version": "v1.0.0",
  "use_case": "reservation_management",
  "ontology_version": 4,
  "languages": [
    "en",
    "fr"
  ],
  "training_fingerprint": "289ce9a2d93e86b1f26b598a139b550f512d3e3b795b0b9315c5c58cd043131c",
  "input_checksums": {
    "use_case": "4d0e43a2ed723f9984c1ffe67fb4f00f98626d7b7319197f47a9198ebf81cc94",
    "train:en": "2641a2649ab7894ce9ee0e38f98e5aada0bfba8a38b7d38dfa9021b849ac8799",
    "train:fr": "1c4fd0692441ff10cc354211ca160bb1d45615252b54d054663f5055f35adc55"
  },
  "created_at": "2026-12-02T13:46:28.939414+00:00"
}

export const metrics = {
  "model": "reservation_management:v1.0.0",
  "evaluation": {
    "use_case": "reservation_management",
    "ontology_version": 4,
    "languages": {
      "en": {
        "language": "en",
        "examples": 221,
        "intent": {
          "threshold": 0.5,
          "argmax": {
            "accuracy": 0.918552036199095,
            "macro_f1": 0.9197228273576172
          },
          "thresholded": {
            "accuracy": 0.7420814479638009,
            "macro_f1": 0.7835607591005238
          },
          "none_rejection": 1.0,
          "false_rejection": 0.2835820895522388,
          "sweep": [
            {
              "threshold": 0.2,
              "accuracy": 0.9095022624434389,
              "macro_f1": 0.9144535396140018,
              "none_rejection": 0.9,
              "false_rejection": 0.06965174129353234
            },
            {
              "threshold": 0.3,
              "accuracy": 0.8506787330316742,
              "macro_f1": 0.8654259227152145,
              "none_rejection": 0.9,
              "false_rejection": 0.14427860696517414
            },
            {
              "threshold": 0.4,
              "accuracy": 0.8144796380090498,
              "macro_f1": 0.8412425914489898,
              "none_rejection": 1.0,
              "false_rejection": 0.20398009950248755
            },
            {
              "threshold": 0.5,
              "accuracy": 0.7420814479638009,
              "macro_f1": 0.7835607591005238,
              "none_rejection": 1.0,
              "false_rejection": 0.2835820895522388
            },
            {
              "threshold": 0.6,
              "accuracy": 0.6515837104072398,
              "macro_f1": 0.7087785243782447,
              "none_rejection": 1.0,
              "false_rejection": 0.38308457711442784
            }
          ],
          "per_intent": {
            "feedback.inquiry": {
              "precision": 1.0,
              "recall": 0.65,
              "support": 20
            },
            "feedback.submit": {
              "precision": 1.0,
              "recall": 0.75,
              "support": 20
            },
            "none": {
              "precision": 0.2597402597402597,
              "recall": 1.0,
              "support": 20
            },
            "policy.cancellation": {
              "precision": 1.0,
              "recall": 0.7,
              "support": 20
            }
          }
        },
        "intent_base": {
          "threshold": 0.5,
          "argmax": {
            "accuracy": 0.8760330578512396,
            "macro_f1": 0.8815524708285264
          },
          "thresholded": {
            "accuracy": 0.6942148760330579,
            "macro_f1": 0.7292373495722778
          },
          "none_rejection": 1.0,
          "false_rejection": 0.36633663366336633,
          "sweep": [
            {
              "threshold": 0.2,
              "accuracy": 0.8677685950413223,
              "macro_f1": 0.8826126216761897,
              "none_rejection": 0.9,
              "false_rejection": 0.10891089108910891
            },
            {
              "threshold": 0.3,
              "accuracy": 0.8016528925619835,
              "macro_f1": 0.8148196417653022,
              "none_rejection": 0.9,
              "false_rejection": 0.19801980198019803
            },
            {
              "threshold": 0.4,
              "accuracy": 0.7603305785123967,
              "macro_f1": 0.7873086090410092,
              "none_rejection": 1.0,
              "false_rejection": 0.2871287128712871
            },
            {
              "threshold": 0.5,
              "accuracy": 0.6942148760330579,
              "macro_f1": 0.7292373495722778,
              "none_rejection": 1.0,
              "false_rejection": 0.36633663366336633
            },
            {
              "threshold": 0.6,
              "accuracy": 0.6033057851239669,
              "macro_f1": 0.6357801438015341,
              "none_rejection": 1.0,
              "false_rejection": 0.4752475247524752
            }
          ],
          "per_intent": {
            "feedback.inquiry": {
              "precision": 1.0,
              "recall": 0.5,
              "support": 10
            },
            "feedback.submit": {
              "precision": 1.0,
              "recall": 0.8,
              "support": 10
            },
            "none": {
              "precision": 0.3508771929824561,
              "recall": 1.0,
              "support": 20
            },
            "policy.cancellation": {
              "precision": 1.0,
              "recall": 0.5,
              "support": 10
            }
          }
        },
        "labels": {},
        "slots_span": {
          "per_slot": {
            "booking_date": {
              "precision": 0.8974358974358975,
              "recall": 0.875,
              "f1": 0.8860759493670887,
              "support": 80
            },
            "booking_reference": {
              "precision": 0.96875,
              "recall": 0.8857142857142857,
              "f1": 0.9253731343283582,
              "support": 70
            },
            "booking_time": {
              "precision": 0.9375,
              "recall": 0.6521739130434783,
              "f1": 0.7692307692307693,
              "support": 46
            }
          },
          "micro": {
            "precision": 0.8972222222222223,
            "recall": 0.7083333333333334,
            "f1": 0.7916666666666667
          }
        },
        "slots_value": {
          "accuracy": 0.7278761061946902,
          "per_slot": {
            "booking_date": {
              "correct": 74,
              "wrong": 2,
              "not_filled": 2,
              "total": 78
            },
            "booking_reference": {
              "correct": 63,
              "wrong": 0,
              "not_filled": 7,
              "total": 70
            },
            "booking_time": {
              "correct": 30,
              "wrong": 2,
              "not_filled": 12,
              "total": 44
            }
          },
          "states": {
            "ambiguous": 3,
            "empty": 614,
            "filled": 342,
            "invalid": 2,
            "missing": 43
          }
        },
        "calibration": {
          "intent_threshold": {
            "best_threshold": 0.2,
            "macro_f1": 0.9144535396140018,
            "accuracy": 0.9095022624434389,
            "none_rejection": 0.9,
            "false_rejection": 0.06965174129353234,
            "default_0_50": {
              "macro_f1": 0.7835607591005238,
              "none_rejection": 1.0,
              "false_rejection": 0.2835820895522388
            },
            "sweep": [
              {
                "threshold": 0.2,
                "accuracy": 0.9095022624434389,
                "macro_f1": 0.9144535396140018,
                "none_rejection": 0.9,
                "false_rejection": 0.06965174129353234
              },
              {
                "threshold": 0.25,
                "accuracy": 0.8778280542986425,
                "macro_f1": 0.8876819227910371,
                "none_rejection": 0.9,
                "false_rejection": 0.10945273631840796
              },
              {
                "threshold": 0.3,
                "accuracy": 0.8506787330316742,
                "macro_f1": 0.8654259227152145,
                "none_rejection": 0.9,
                "false_rejection": 0.14427860696517414
              },
              {
                "threshold": 0.35,
                "accuracy": 0.8371040723981901,
                "macro_f1": 0.8558112300013683,
                "none_rejection": 1.0,
                "false_rejection": 0.17412935323383086
              },
              {
                "threshold": 0.4,
                "accuracy": 0.8144796380090498,
                "macro_f1": 0.8412425914489898,
                "none_rejection": 1.0,
                "false_rejection": 0.20398009950248755
              },
              {
                "threshold": 0.45,
                "accuracy": 0.7873303167420814,
                "macro_f1": 0.8203104638569569,
                "none_rejection": 1.0,
                "false_rejection": 0.23383084577114427
              },
              {
                "threshold": 0.5,
                "accuracy": 0.7420814479638009,
                "macro_f1": 0.7835607591005238,
                "none_rejection": 1.0,
                "false_rejection": 0.2835820895522388
              },
              {
                "threshold": 0.55,
                "accuracy": 0.7285067873303167,
                "macro_f1": 0.7740324553721684,
                "none_rejection": 1.0,
                "false_rejection": 0.29850746268656714
              },
              {
                "threshold": 0.6,
                "accuracy": 0.6515837104072398,
                "macro_f1": 0.7087785243782447,
                "none_rejection": 1.0,
                "false_rejection": 0.38308457711442784
              },
              {
                "threshold": 0.65,
                "accuracy": 0.5927601809954751,
                "macro_f1": 0.6570003187619761,
                "none_rejection": 1.0,
                "false_rejection": 0.44776119402985076
              },
              {
                "threshold": 0.7,
                "accuracy": 0.5339366515837104,
                "macro_f1": 0.6014204248023167,
                "none_rejection": 1.0,
                "false_rejection": 0.5124378109452736
              },
              {
                "threshold": 0.75,
                "accuracy": 0.45701357466063347,
                "macro_f1": 0.5208673512959785,
                "none_rejection": 1.0,
                "false_rejection": 0.5970149253731343
              },
              {
                "threshold": 0.8,
                "accuracy": 0.38461538461538464,
                "macro_f1": 0.44254909145191274,
                "none_rejection": 1.0,
                "false_rejection": 0.6766169154228856
              },
              {
                "threshold": 0.85,
                "accuracy": 0.3167420814479638,
                "macro_f1": 0.3626981907734915,
                "none_rejection": 1.0,
                "false_rejection": 0.7512437810945274
              },
              {
                "threshold": 0.9,
                "accuracy": 0.25339366515837103,
                "macro_f1": 0.28186992372859526,
                "none_rejection": 1.0,
                "false_rejection": 0.8208955223880597
              }
            ]
          },
          "slot_threshold": {
            "best_threshold": 0.4,
            "f1": 0.7831632653061226,
            "precision": 0.8924418604651163,
            "recall": 0.6977272727272728,
            "sweep": [
              {
                "threshold": 0.2,
                "precision": 0.882183908045977,
                "recall": 0.6977272727272728,
                "f1": 0.7791878172588832
              },
              {
                "threshold": 0.25,
                "precision": 0.882183908045977,
                "recall": 0.6977272727272728,
                "f1": 0.7791878172588832
              },
              {
                "threshold": 0.3,
                "precision": 0.882183908045977,
                "recall": 0.6977272727272728,
                "f1": 0.7791878172588832
              },
              {
                "threshold": 0.35,
                "precision": 0.8872832369942196,
                "recall": 0.6977272727272728,
                "f1": 0.7811704834605598
              },
              {
                "threshold": 0.4,
                "precision": 0.8924418604651163,
                "recall": 0.6977272727272728,
                "f1": 0.7831632653061226
              },
              {
                "threshold": 0.45,
                "precision": 0.892128279883382,
                "recall": 0.6954545454545454,
                "f1": 0.7816091954022989
              },
              {
                "threshold": 0.5,
                "precision": 0.8918128654970761,
                "recall": 0.6931818181818182,
                "f1": 0.7800511508951407
              },
              {
                "threshold": 0.55,
                "precision": 0.8970588235294118,
                "recall": 0.6931818181818182,
                "f1": 0.7820512820512822
              },
              {
                "threshold": 0.6,
                "precision": 0.8970588235294118,
                "recall": 0.6931818181818182,
                "f1": 0.7820512820512822
              },
              {
                "threshold": 0.65,
                "precision": 0.8964497041420119,
                "recall": 0.6886363636363636,
                "f1": 0.7789203084832905
              },
              {
                "threshold": 0.7,
                "precision": 0.8958333333333334,
                "recall": 0.6840909090909091,
                "f1": 0.7757731958762886
              },
              {
                "threshold": 0.75,
                "precision": 0.8955223880597015,
                "recall": 0.6818181818181818,
                "f1": 0.7741935483870968
              },
              {
                "threshold": 0.8,
                "precision": 0.8996960486322189,
                "recall": 0.6727272727272727,
                "f1": 0.7698309492847855
              },
              {
                "threshold": 0.85,
                "precision": 0.9099378881987578,
                "recall": 0.6659090909090909,
                "f1": 0.769028871391076
              },
              {
                "threshold": 0.9,
                "precision": 0.9137380191693291,
                "recall": 0.65,
                "f1": 0.7596281540504648
              }
            ]
          }
        }
      },
      "fr": {
        "language": "fr",
        "examples": 221,
        "intent": {
          "threshold": 0.5,
          "argmax": {
            "accuracy": 0.9230769230769231,
            "macro_f1": 0.9196289142120114
          },
          "thresholded": {
            "accuracy": 0.6923076923076923,
            "macro_f1": 0.7362632247799713
          },
          "none_rejection": 1.0,
          "false_rejection": 0.3383084577114428,
          "sweep": [
            {
              "threshold": 0.2,
              "accuracy": 0.918552036199095,
              "macro_f1": 0.9155582334074573,
              "none_rejection": 0.95,
              "false_rejection": 0.029850746268656716
            },
            {
              "threshold": 0.3,
              "accuracy": 0.8506787330316742,
              "macro_f1": 0.8593361928108599,
              "none_rejection": 1.0,
              "false_rejection": 0.13930348258706468
            },
            {
              "threshold": 0.4,
              "accuracy": 0.7692307692307693,
              "macro_f1": 0.8015406559165527,
              "none_rejection": 1.0,
              "false_rejection": 0.24875621890547264
            },
            {
              "threshold": 0.5,
              "accuracy": 0.6923076923076923,
              "macro_f1": 0.7362632247799713,
              "none_rejection": 1.0,
              "false_rejection": 0.3383084577114428
            },
            {
              "threshold": 0.6,
              "accuracy": 0.6018099547511312,
              "macro_f1": 0.6572070087269725,
              "none_rejection": 1.0,
              "false_rejection": 0.43781094527363185
            }
          ],
          "per_intent": {
            "feedback.inquiry": {
              "precision": 1.0,
              "recall": 0.5,
              "support": 20
            },
            "feedback.submit": {
              "precision": 1.0,
              "recall": 0.6,
              "support": 20
            },
            "none": {
              "precision": 0.22727272727272727,
              "recall": 1.0,
              "support": 20
            },
            "policy.cancellation": {
              "precision": 1.0,
              "recall": 0.65,
              "support": 20
            }
          }
        },
        "intent_base": {
          "threshold": 0.5,
          "argmax": {
            "accuracy": 0.8842975206611571,
            "macro_f1": 0.8729942895585122
          },
          "thresholded": {
            "accuracy": 0.6446280991735537,
            "macro_f1": 0.6709398778747946
          },
          "none_rejection": 1.0,
          "false_rejection": 0.42574257425742573,
          "sweep": [
            {
              "threshold": 0.2,
              "accuracy": 0.8760330578512396,
              "macro_f1": 0.8672138778733924,
              "none_rejection": 0.95,
              "false_rejection": 0.039603960396039604
            },
            {
              "threshold": 0.3,
              "accuracy": 0.8016528925619835,
              "macro_f1": 0.8083626899416374,
              "none_rejection": 1.0,
              "false_rejection": 0.19801980198019803
            },
            {
              "threshold": 0.4,
              "accuracy": 0.6942148760330579,
              "macro_f1": 0.7167578848271222,
              "none_rejection": 1.0,
              "false_rejection": 0.3564356435643564
            },
            {
              "threshold": 0.5,
              "accuracy": 0.6446280991735537,
              "macro_f1": 0.6709398778747946,
              "none_rejection": 1.0,
              "false_rejection": 0.42574257425742573
            },
            {
              "threshold": 0.6,
              "accuracy": 0.5702479338842975,
              "macro_f1": 0.5944971689198858,
              "none_rejection": 1.0,
              "false_rejection": 0.5148514851485149
            }
          ],
          "per_intent": {
            "feedback.inquiry": {
              "precision": 1.0,
              "recall": 0.3,
              "support": 10
            },
            "feedback.submit": {
              "precision": 1.0,
              "recall": 0.5,
              "support": 10
            },
            "none": {
              "precision": 0.31746031746031744,
              "recall": 1.0,
              "support": 20
            },
            "policy.cancellation": {
              "precision": 1.0,
              "recall": 0.4,
              "support": 10
            }
          }
        },
        "labels": {},
        "slots_span": {
          "per_slot": {
            "booking_date": {
              "precision": 0.8947368421052632,
              "recall": 0.85,
              "f1": 0.8717948717948718,
              "support": 80
            },
            "booking_reference": {
              "precision": 1.0,
              "recall": 0.9428571428571428,
              "f1": 0.9705882352941176,
              "support": 70
            },
            "booking_time": {
              "precision": 0.8421052631578947,
              "recall": 0.6956521739130435,
              "f1": 0.761904761904762,
              "support": 46
            }
          },
          "micro": {
            "precision": 0.9322033898305084,
            "recall": 0.7236842105263158,
            "f1": 0.8148148148148149
          }
        },
        "slots_value": {
          "accuracy": 0.7389380530973452,
          "per_slot": {
            "booking_date": {
              "correct": 72,
              "wrong": 2,
              "not_filled": 4,
              "total": 78
            },
            "booking_reference": {
              "correct": 66,
              "wrong": 0,
              "not_filled": 4,
              "total": 70
            },
            "booking_time": {
              "correct": 34,
              "wrong": 2,
              "not_filled": 8,
              "total": 44
            }
          },
          "states": {
            "empty": 606,
            "filled": 348,
            "invalid": 4,
            "missing": 46
          }
        },
        "calibration": {
          "intent_threshold": {
            "best_threshold": 0.2,
            "macro_f1": 0.9155582334074573,
            "accuracy": 0.918552036199095,
            "none_rejection": 0.95,
            "false_rejection": 0.029850746268656716,
            "default_0_50": {
              "macro_f1": 0.7362632247799713,
              "none_rejection": 1.0,
              "false_rejection": 0.3383084577114428
            },
            "sweep": [
              {
                "threshold": 0.2,
                "accuracy": 0.918552036199095,
                "macro_f1": 0.9155582334074573,
                "none_rejection": 0.95,
                "false_rejection": 0.029850746268656716
              },
              {
                "threshold": 0.25,
                "accuracy": 0.9049773755656109,
                "macro_f1": 0.9049453481899018,
                "none_rejection": 1.0,
                "false_rejection": 0.06467661691542288
              },
              {
                "threshold": 0.3,
                "accuracy": 0.8506787330316742,
                "macro_f1": 0.8593361928108599,
                "none_rejection": 1.0,
                "false_rejection": 0.13930348258706468
              },
              {
                "threshold": 0.35,
                "accuracy": 0.8144796380090498,
                "macro_f1": 0.8364958246716356,
                "none_rejection": 1.0,
                "false_rejection": 0.19402985074626866
              },
              {
                "threshold": 0.4,
                "accuracy": 0.7692307692307693,
                "macro_f1": 0.8015406559165527,
                "none_rejection": 1.0,
                "false_rejection": 0.24875621890547264
              },
              {
                "threshold": 0.45,
                "accuracy": 0.7330316742081447,
                "macro_f1": 0.772991297314531,
                "none_rejection": 1.0,
                "false_rejection": 0.2885572139303483
              },
              {
                "threshold": 0.5,
                "accuracy": 0.6923076923076923,
                "macro_f1": 0.7362632247799713,
                "none_rejection": 1.0,
                "false_rejection": 0.3383084577114428
              },
              {
                "threshold": 0.55,
                "accuracy": 0.6470588235294118,
                "macro_f1": 0.6948543011188689,
                "none_rejection": 1.0,
                "false_rejection": 0.3880597014925373
              },
              {
                "threshold": 0.6,
                "accuracy": 0.6018099547511312,
                "macro_f1": 0.6572070087269725,
                "none_rejection": 1.0,
                "false_rejection": 0.43781094527363185
              },
              {
                "threshold": 0.65,
                "accuracy": 0.5475113122171946,
                "macro_f1": 0.6016763516763516,
                "none_rejection": 1.0,
                "false_rejection": 0.4975124378109453
              },
              {
                "threshold": 0.7,
                "accuracy": 0.48868778280542985,
                "macro_f1": 0.5355980944216238,
                "none_rejection": 1.0,
                "false_rejection": 0.5621890547263682
              },
              {
                "threshold": 0.75,
                "accuracy": 0.4479638009049774,
                "macro_f1": 0.4956689297310258,
                "none_rejection": 1.0,
                "false_rejection": 0.6069651741293532
              },
              {
                "threshold": 0.8,
                "accuracy": 0.3574660633484163,
                "macro_f1": 0.40766422483064163,
                "none_rejection": 1.0,
                "false_rejection": 0.7064676616915423
              },
              {
                "threshold": 0.85,
                "accuracy": 0.27149321266968324,
                "macro_f1": 0.3055212495953455,
                "none_rejection": 1.0,
                "false_rejection": 0.8009950248756219
              },
              {
                "threshold": 0.9,
                "accuracy": 0.18099547511312217,
                "macro_f1": 0.1697720678143836,
                "none_rejection": 1.0,
                "false_rejection": 0.900497512437811
              }
            ]
          },
          "slot_threshold": {
            "best_threshold": 0.5,
            "f1": 0.7868020304568528,
            "precision": 0.8908045977011494,
            "recall": 0.7045454545454546,
            "sweep": [
              {
                "threshold": 0.2,
                "precision": 0.8908045977011494,
                "recall": 0.7045454545454546,
                "f1": 0.7868020304568528
              },
              {
                "threshold": 0.25,
                "precision": 0.8908045977011494,
                "recall": 0.7045454545454546,
                "f1": 0.7868020304568528
              },
              {
                "threshold": 0.3,
                "precision": 0.8908045977011494,
                "recall": 0.7045454545454546,
                "f1": 0.7868020304568528
              },
              {
                "threshold": 0.35,
                "precision": 0.8908045977011494,
                "recall": 0.7045454545454546,
                "f1": 0.7868020304568528
              },
              {
                "threshold": 0.4,
                "precision": 0.8908045977011494,
                "recall": 0.7045454545454546,
                "f1": 0.7868020304568528
              },
              {
                "threshold": 0.45,
                "precision": 0.8908045977011494,
                "recall": 0.7045454545454546,
                "f1": 0.7868020304568528
              },
              {
                "threshold": 0.5,
                "precision": 0.8908045977011494,
                "recall": 0.7045454545454546,
                "f1": 0.7868020304568528
              },
              {
                "threshold": 0.55,
                "precision": 0.8901734104046243,
                "recall": 0.7,
                "f1": 0.7837150127226463
              },
              {
                "threshold": 0.6,
                "precision": 0.8901734104046243,
                "recall": 0.7,
                "f1": 0.7837150127226463
              },
              {
                "threshold": 0.65,
                "precision": 0.8901734104046243,
                "recall": 0.7,
                "f1": 0.7837150127226463
              },
              {
                "threshold": 0.7,
                "precision": 0.8895348837209303,
                "recall": 0.6954545454545454,
                "f1": 0.7806122448979591
              },
              {
                "threshold": 0.75,
                "precision": 0.8895348837209303,
                "recall": 0.6954545454545454,
                "f1": 0.7806122448979591
              },
              {
                "threshold": 0.8,
                "precision": 0.888235294117647,
                "recall": 0.6863636363636364,
                "f1": 0.7743589743589743
              },
              {
                "threshold": 0.85,
                "precision": 0.8875739644970414,
                "recall": 0.6818181818181818,
                "f1": 0.7712082262210797
              },
              {
                "threshold": 0.9,
                "precision": 0.8902077151335311,
                "recall": 0.6818181818181818,
                "f1": 0.7722007722007722
              }
            ]
          }
        }
      }
    },
    "recommended_thresholds": {
      "language": 0.8,
      "intent": 0.2,
      "slot": 0.45
    }
  },
  "evaluated_at": "2026-12-02T14:42:48.295047+00:00",
  "training": {
    "classifiers": {
      "en": {
        "intent": {
          "train_examples": 620,
          "eval_examples": 221,
          "threshold": 0.5,
          "argmax": {
            "accuracy": 0.918552036199095,
            "macro_f1": 0.9197228273576172
          },
          "thresholded": {
            "accuracy": 0.7420814479638009,
            "macro_f1": 0.7835607591005238
          },
          "none_rejection": 1.0,
          "false_rejection": 0.2835820895522388,
          "sweep": [
            {
              "threshold": 0.2,
              "accuracy": 0.9095022624434389,
              "macro_f1": 0.9144535396140018,
              "none_rejection": 0.9,
              "false_rejection": 0.06965174129353234
            },
            {
              "threshold": 0.3,
              "accuracy": 0.8506787330316742,
              "macro_f1": 0.8654259227152145,
              "none_rejection": 0.9,
              "false_rejection": 0.14427860696517414
            },
            {
              "threshold": 0.4,
              "accuracy": 0.8144796380090498,
              "macro_f1": 0.8412425914489898,
              "none_rejection": 1.0,
              "false_rejection": 0.20398009950248755
            }
          ],
          "per_intent": {
            "feedback.inquiry": {
              "precision": 1.0,
              "recall": 0.65,
              "support": 20
            },
            "feedback.submit": {
              "precision": 1.0,
              "recall": 0.75,
              "support": 20
            },
            "none": {
              "precision": 0.2597402597402597,
              "recall": 1.0,
              "support": 20
            }
          },
          "base_sentences": {
            "examples": 121,
            "accuracy": 0.8760330578512396,
            "macro_f1": 0.8815524708285264
          }
        }
      },
      "fr": {
        "intent": {
          "train_examples": 642,
          "eval_examples": 221,
          "threshold": 0.5,
          "argmax": {
            "accuracy": 0.9230769230769231,
            "macro_f1": 0.9196289142120114
          },
          "thresholded": {
            "accuracy": 0.6923076923076923,
            "macro_f1": 0.7362632247799713
          },
          "none_rejection": 1.0,
          "false_rejection": 0.3383084577114428,
          "sweep": [
            {
              "threshold": 0.2,
              "accuracy": 0.918552036199095,
              "macro_f1": 0.9155582334074573,
              "none_rejection": 0.95,
              "false_rejection": 0.029850746268656716
            },
            {
              "threshold": 0.3,
              "accuracy": 0.8506787330316742,
              "macro_f1": 0.8593361928108599,
              "none_rejection": 1.0,
              "false_rejection": 0.13930348258706468
            },
            {
              "threshold": 0.4,
              "accuracy": 0.7692307692307693,
              "macro_f1": 0.8015406559165527,
              "none_rejection": 1.0,
              "false_rejection": 0.24875621890547264
            }
          ],
          "per_intent": {
            "feedback.inquiry": {
              "precision": 1.0,
              "recall": 0.5,
              "support": 20
            },
            "feedback.submit": {
              "precision": 1.0,
              "recall": 0.6,
              "support": 20
            },
            "none": {
              "precision": 0.22727272727272727,
              "recall": 1.0,
              "support": 20
            }
          },
          "base_sentences": {
            "examples": 121,
            "accuracy": 0.8842975206611571,
            "macro_f1": 0.8729942895585122
          }
        }
      }
    },
    "slots": {
      "en": {
        "train_examples": 557,
        "dev_examples": 63,
        "eval_examples": 221,
        "epochs_run": 19,
        "eval": {
          "per_slot": {
            "booking_date": {
              "precision": 0.8974358974358975,
              "recall": 0.875,
              "f1": 0.8860759493670887,
              "support": 80
            },
            "booking_reference": {
              "precision": 0.96875,
              "recall": 0.8857142857142857,
              "f1": 0.9253731343283582,
              "support": 70
            },
            "booking_time": {
              "precision": 0.9375,
              "recall": 0.6521739130434783,
              "f1": 0.7692307692307693,
              "support": 46
            }
          },
          "micro": {
            "precision": 0.8972222222222223,
            "recall": 0.7083333333333334,
            "f1": 0.7916666666666667
          }
        }
      },
      "fr": {
        "train_examples": 576,
        "dev_examples": 66,
        "eval_examples": 221,
        "epochs_run": 28,
        "eval": {
          "per_slot": {
            "booking_date": {
              "precision": 0.8947368421052632,
              "recall": 0.85,
              "f1": 0.8717948717948718,
              "support": 80
            },
            "booking_reference": {
              "precision": 1.0,
              "recall": 0.9428571428571428,
              "f1": 0.9705882352941176,
              "support": 70
            },
            "booking_time": {
              "precision": 0.8421052631578947,
              "recall": 0.6956521739130435,
              "f1": 0.761904761904762,
              "support": 46
            }
          },
          "micro": {
            "precision": 0.9322033898305084,
            "recall": 0.7236842105263158,
            "f1": 0.8148148148148149
          }
        }
      }
    }
  }
}
