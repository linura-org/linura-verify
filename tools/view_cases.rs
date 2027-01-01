// Each field witnesses a separate observable effect on the same input bytes.
macro_rules! observations {
    ($module:ident) => {{
        let mut bytes = [11, 22, 33, 44];
        let parent = $module::acquire(&bytes, 1, 3);
        let last = parent.as_ref().and_then(|p| p.read(2));
        let child = parent.as_ref().and_then(|p| p.subloan(1, 2));
        let inner = child.as_ref().and_then(|p| p.read(1));
        let present = parent.is_some();
        let success = $module::update(&mut bytes, 2, 77);
        let outside = $module::update(&mut bytes, 4, 99);
        (present, last, inner, success, outside, bytes)
    }};
}

// A write followed by a read at the requested index can miss a coupled
// addressing error. Also inspect every other location and the owner.
macro_rules! round_trip {
    ($module:ident, $initial:expr, $index:expr) => {{
        let mut bytes = $initial;
        assert!($module::update(&mut bytes, $index, 77));
        let loan = $module::acquire(&bytes, 0, bytes.len()).unwrap();
        let reads = std::array::from_fn::<_, 4, _>(|j| loan.read(j).unwrap());
        loan.release();
        (reads, bytes)
    }};
}

fn check_indices() {
    let original = [11, 22, 33, 44];
    for i in 1..original.len() {
        let mut expected = original;
        expected[i] = 77;
        assert_eq!(round_trip!(v0, original, i), (expected, expected));
        assert_eq!(round_trip!(v1, original, i), (expected, expected));
        assert_eq!(round_trip!(v2, original, i), (expected, expected));
        let (reads, bytes) = round_trip!(v14, original, i);
        assert_eq!(reads[i], expected[i]);
        assert_eq!(reads, [77; 4]);
        assert_eq!(bytes, [77, 22, 33, 44]);
        assert_ne!(bytes, expected);
    }
}

fn main() {
    check_indices();
    let baseline = observations!(v0);
    assert_eq!(
        baseline,
        (true, Some(44), Some(44), true, false, [11, 22, 77, 44])
    );
    assert_eq!(observations!(v1), baseline);
    assert_eq!(observations!(v2), baseline);
    assert_eq!(observations!(v3).1, None);
    assert!(!observations!(v4).0);
    assert_eq!(observations!(v5).1, Some(33));
    assert_eq!(observations!(v6).2, Some(33));
    assert_eq!(observations!(v7).2, None);
    assert_eq!(observations!(v8).1, Some(22));
    assert_eq!(observations!(v9).5, [99, 22, 33, 44]);
    assert_eq!(observations!(v10).5, [11, 22, 0, 44]);
    assert!(!observations!(v11).3);
    assert!(observations!(v12).4);
    assert_eq!(observations!(v13), baseline);
    println!("15 view controls");
}
